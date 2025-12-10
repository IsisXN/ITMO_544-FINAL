#!/usr/bin/env python3
import boto3, json, time, os
from botocore.exceptions import ClientError

#CONFIGURATION 
REGION = os.environ.get("AWS_REGION", "us-east-2")
INSTANCE_TYPE = os.environ.get("INSTANCE_TYPE", "t3.micro")
KEY_NAME = os.environ.get("KEY_NAME", "resume-key")
KEY_FILE = os.environ.get("KEY_FILE", "resume-key.pem")
SECURITY_GROUP_ID = "sg-0dbdb4a13c17758ed"
RESUME_BUCKET_NAME = os.environ.get("RESUME_BUCKET_NAME", f"resume-parser-bucket-{int(time.time())}")
IAM_ROLE_NAME = "ResumeParserEC2Role"
IAM_POLICY_NAME = "ResumeParserS3Policy"
UBUNTU_OWNER = "099720109477"
UBUNTU_FILTER = "ubuntu/images/hvm-ssd/ubuntu-jammy-22.04-amd64-server-*"

# Existing network resources
VPC_ID = "vpc-009514bc9c95beec1"
SUBNET_IDS = ["subnet-043d49066822fc263", "subnet-06230c2103fd3d0e1"]
IGW_ID = "igw-0d16762fdd20d5c78"

#AWS CLIENTS
ec2 = boto3.client('ec2', region_name=REGION)
s3 = boto3.client('s3', region_name=REGION)
iam = boto3.client('iam', region_name=REGION)

state = {}

def save_state():
    os.makedirs('infra', exist_ok=True)
    with open('infra/state.json', 'w') as f:
        json.dump(state, f, indent=2)

#KEYPAI
def ensure_keypair():
    try:
        ec2.describe_key_pairs(KeyNames=[KEY_NAME])
        print("Key pair exists:", KEY_NAME)
    except ClientError as e:
        if 'InvalidKeyPair.NotFound' in str(e):
            print("Creating key pair:", KEY_NAME)
            resp = ec2.create_key_pair(KeyName=KEY_NAME)
            with open(KEY_FILE, 'w') as f:
                f.write(resp['KeyMaterial'])
            os.chmod(KEY_FILE, 0o400)
            print("Wrote key file:", KEY_FILE)
        else:
            raise

# S3 BUCKET
def ensure_bucket():
    try:
        s3.head_bucket(Bucket=RESUME_BUCKET_NAME)
        print("S3 bucket exists:", RESUME_BUCKET_NAME)
    except ClientError:
        print("Creating bucket:", RESUME_BUCKET_NAME)
        kwargs = {'Bucket': RESUME_BUCKET_NAME}
        if REGION != 'us-east-1':
            kwargs['CreateBucketConfiguration'] = {'LocationConstraint': REGION}
        s3.create_bucket(**kwargs)
    state['s3_bucket'] = RESUME_BUCKET_NAME
    save_state()

#IAM ROLE 
def ensure_iam_role_for_s3(bucket_name):
    assume_doc = {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Principal": {"Service": "ec2.amazonaws.com"},
            "Action": "sts:AssumeRole"
        }]
    }
    # Create role if missing
    try:
        iam.get_role(RoleName=IAM_ROLE_NAME)
        print("IAM role exists:", IAM_ROLE_NAME)
    except ClientError:
        print("Creating role:", IAM_ROLE_NAME)
        iam.create_role(RoleName=IAM_ROLE_NAME, AssumeRolePolicyDocument=json.dumps(assume_doc))

    # Attach inline policy
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect":"Allow",
             "Action":["s3:PutObject","s3:PutObjectAcl","s3:GetObject","s3:ListBucket"],
             "Resource":[f"arn:aws:s3:::{bucket_name}", f"arn:aws:s3:::{bucket_name}/*"]},
            {"Effect":"Allow","Action":["logs:CreateLogGroup","logs:CreateLogStream","logs:PutLogEvents"],"Resource":"*"}
        ]
    }
    iam.put_role_policy(RoleName=IAM_ROLE_NAME, PolicyName=IAM_POLICY_NAME, PolicyDocument=json.dumps(policy))

    # Attach instance profile if possible
    try:
        iam.get_instance_profile(InstanceProfileName=IAM_ROLE_NAME)
        print(f"Instance profile exists for {IAM_ROLE_NAME}")
    except ClientError:
        try:
            iam.create_instance_profile(InstanceProfileName=IAM_ROLE_NAME)
        except ClientError:
            print(f"Skipping instance profile creation for {IAM_ROLE_NAME} (already exists or insufficient permissions)")
    try:
        iam.add_role_to_instance_profile(InstanceProfileName=IAM_ROLE_NAME, RoleName=IAM_ROLE_NAME)
    except ClientError:
        pass

    state['iam_role'] = IAM_ROLE_NAME
    save_state()
    return IAM_ROLE_NAME

#LAUNCH INSTANCES
def launch_instances(iam_profile_name):
    # Get latest Ubuntu AMI
    images = ec2.describe_images(Owners=[UBUNTU_OWNER], Filters=[{'Name':'name','Values':[UBUNTU_FILTER]}])
    images_sorted = sorted(images['Images'], key=lambda x: x['CreationDate'])
    ami_id = images_sorted[-1]['ImageId']
    print("Using AMI:", ami_id)

    # Backend instance
    backend_user_data = f"""#!/bin/bash
set -e
apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-pip git
cd /home/ubuntu
git clone https://github.com/IsisXN/ITMO_544-FINAL.git || true
cd ITMO_544-FINAL/itmo544-resume-parser/backend
python3 -m pip install --upgrade pip
pip3 install -r requirements.txt
cat > /etc/profile.d/resume_env.sh <<'EOF'
export RESUME_BUCKET_NAME={RESUME_BUCKET_NAME}
EOF
cat > /etc/systemd/system/resume-backend.service <<'EOF'
[Unit]
Description=Resume Parser Backend
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/ITMO_544-FINAL/itmo544-resume-parser/backend
Environment="RESUME_BUCKET_NAME={RESUME_BUCKET_NAME}"
ExecStart=/usr/bin/gunicorn -w 3 -b 0.0.0.0:5000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable resume-backend
systemctl start resume-backend
"""

    resp = ec2.run_instances(
        ImageId=ami_id,
        InstanceType=INSTANCE_TYPE,
        MinCount=1,
        MaxCount=1,
        KeyName=KEY_NAME,
        SubnetId=SUBNET_IDS[0],
        SecurityGroupIds=[SECURITY_GROUP_ID],
        IamInstanceProfile={'Name': iam_profile_name},
        UserData=backend_user_data,
        TagSpecifications=[{'ResourceType':'instance','Tags':[{'Key':'Name','Value':'resume-backend'}]}]
    )
    backend_id = resp['Instances'][0]['InstanceId']
    ec2.get_waiter('instance_running').wait(InstanceIds=[backend_id])
    backend_ip = ec2.describe_instances(InstanceIds=[backend_id])['Reservations'][0]['Instances'][0].get('PublicIpAddress')
    state['backend_instance_id'] = backend_id
    state['backend_public_ip'] = backend_ip
    save_state()
    print("Backend launched:", backend_id, backend_ip)

    # Frontend instance
    frontend_user_data = f"""#!/bin/bash
set -e
apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get install -y nginx git
cd /var/www/html
rm -rf *
git clone https://github.com/IsisXN/ITMO_544-FINAL.git tmp || true
cp -r tmp/itmo544-resume-parser/frontend/* /var/www/html/
echo "http://{backend_ip}:5000" > /var/www/html/backend.txt || true
systemctl enable nginx
systemctl restart nginx
"""
    resp = ec2.run_instances(
        ImageId=ami_id,
        InstanceType=INSTANCE_TYPE,
        MinCount=1,
        MaxCount=1,
        KeyName=KEY_NAME,
        SubnetId=SUBNET_IDS[0],
        SecurityGroupIds=[SECURITY_GROUP_ID],
        UserData=frontend_user_data,
        TagSpecifications=[{'ResourceType':'instance','Tags':[{'Key':'Name','Value':'resume-frontend'}]}]
    )
    frontend_id = resp['Instances'][0]['InstanceId']
    ec2.get_waiter('instance_running').wait(InstanceIds=[frontend_id])
    frontend_ip = ec2.describe_instances(InstanceIds=[frontend_id])['Reservations'][0]['Instances'][0].get('PublicIpAddress')
    state['frontend_instance_id'] = frontend_id
    state['frontend_public_ip'] = frontend_ip
    save_state()
    print("Frontend launched:", frontend_id, frontend_ip)

#MAIN 
def main():
    print("Starting infra creation in region", REGION)
    ensure_keypair()
    ensure_bucket()
    iam_role = ensure_iam_role_for_s3(RESUME_BUCKET_NAME)
    launch_instances(iam_role)
    print("Infrastructure created. State saved to infra/state.json")
    print(json.dumps(state, indent=2))

if __name__ == '__main__':
    main()
