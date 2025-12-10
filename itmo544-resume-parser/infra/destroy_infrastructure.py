cat > infra/destroy_infrastructure.py <<'PY'
#!/usr/bin/env python3
import boto3, json, os, time
from botocore.exceptions import ClientError

REGION = os.environ.get('AWS_REGION','us-east-1')
ec2 = boto3.client('ec2', region_name=REGION)
autoscaling = boto3.client('autoscaling', region_name=REGION)
elbv2 = boto3.client('elbv2', region_name=REGION)
s3 = boto3.resource('s3', region_name=REGION)
iam = boto3.client('iam', region_name=REGION)
sns = boto3.client('sns', region_name=REGION)

if not os.path.exists('infra/state.json'):
    raise SystemExit("infra/state.json not found. Nothing to destroy.")

state = json.load(open('infra/state.json'))

# ASG + ALB teardown
if 'asg_name' in state:
    try:
        autoscaling.update_auto_scaling_group(AutoScalingGroupName=state['asg_name'], MinSize=0, DesiredCapacity=0)
        autoscaling.delete_auto_scaling_group(AutoScalingGroupName=state['asg_name'], ForceDelete=True)
        print("Deleted ASG:", state['asg_name'])
    except Exception as e:
        print("ASG delete error:", e)
if 'alb_arn' in state:
    try:
        listeners = elbv2.describe_listeners(LoadBalancerArn=state['alb_arn'])['Listeners']
        for l in listeners:
            elbv2.delete_listener(ListenerArn=l['ListenerArn'])
        elbv2.delete_load_balancer(LoadBalancerArn=state['alb_arn'])
        print("Deleted ALB:", state['alb_arn'])
    except Exception as e:
        print("ALB delete error:", e)

# terminate instances
insts = []
for k in ('backend_instance_id','frontend_instance_id'):
    if k in state:
        insts.append(state[k])
if insts:
    try:
        ec2.terminate_instances(InstanceIds=insts)
        waiter = ec2.get_waiter('instance_terminated')
        waiter.wait(InstanceIds=insts)
        print("Terminated instances:", insts)
    except Exception as e:
        print("Instance termination error:", e)

# delete launch template
if 'launch_template_id' in state:
    try:
        ec2.delete_launch_template(LaunchTemplateId=state['launch_template_id'])
        print("Deleted launch template")
    except Exception as e:
        print("Launch template error:", e)

# deregister AMI
if 'ami_id' in state:
    try:
        ec2.deregister_image(ImageId=state['ami_id'])
        print("Deregistered AMI:", state['ami_id'])
    except Exception as e:
        print("AMI dereg error:", e)

# delete target group
if 'target_group_arn' in state:
    try:
        elbv2.delete_target_group(TargetGroupArn=state['target_group_arn'])
        print("Deleted target group")
    except Exception as e:
        print("Target group error:", e)

# delete security group
if 'security_group_id' in state:
    try:
        ec2.delete_security_group(GroupId=state['security_group_id'])
        print("Deleted security group")
    except Exception as e:
        print("SG delete error:", e)

# detach & delete IGW
if 'igw_id' in state and 'vpc_id' in state:
    try:
        ec2.detach_internet_gateway(InternetGatewayId=state['igw_id'], VpcId=state['vpc_id'])
        ec2.delete_internet_gateway(InternetGatewayId=state['igw_id'])
        print("Deleted IGW")
    except Exception as e:
        print("IGW delete error:", e)

# delete route table
if 'route_table_id' in state:
    try:
        rtb = ec2.describe_route_tables(RouteTableIds=[state['route_table_id']])['RouteTables'][0]
        for assoc in rtb.get('Associations', []):
            if not assoc.get('Main'):
                ec2.disassociate_route_table(AssociationId=assoc['RouteTableAssociationId'])
        ec2.delete_route_table(RouteTableId=state['route_table_id'])
        print("Deleted route table")
    except Exception as e:
        print("Route table error:", e)

# delete subnets
for sid in state.get('subnets', []):
    try:
        ec2.delete_subnet(SubnetId=sid)
        print("Deleted subnet:", sid)
    except Exception as e:
        print("Subnet delete error:", e)

# delete VPC
if 'vpc_id' in state:
    try:
        ec2.delete_vpc(VpcId=state['vpc_id'])
        print("Deleted VPC:", state['vpc_id'])
    except Exception as e:
        print("VPC delete error:", e)

# empty and delete S3 bucket
if 's3_bucket' in state:
    try:
        bucket = s3.Bucket(state['s3_bucket'])
        bucket.objects.all().delete()
        bucket.delete()
        print("Deleted S3 bucket:", state['s3_bucket'])
    except Exception as e:
        print("S3 delete error:", e)

# delete IAM role & instance profile
if 'iam_role' in state:
    role = state['iam_role']
    try:
        pols = iam.list_role_policies(RoleName=role)['PolicyNames']
        for pn in pols:
            iam.delete_role_policy(RoleName=role, PolicyName=pn)
        try:
            iam.remove_role_from_instance_profile(InstanceProfileName=role, RoleName=role)
        except Exception:
            pass
        try:
            iam.delete_instance_profile(InstanceProfileName=role)
        except Exception:
            pass
        iam.delete_role(RoleName=role)
        print("Deleted IAM role:", role)
    except Exception as e:
        print("IAM delete error:", e)

# delete SNS topic
if 'sns_topic' in state:
    try:
        sns.delete_topic(TopicArn=state['sns_topic'])
        print("Deleted SNS topic")
    except Exception as e:
        print("SNS delete error:", e)

# remove infra/state.json
try:
    os.remove('infra/state.json')
except Exception:
    pass

print("Teardown completed.")
PY
