cat > infra/create_ami_and_asg.py <<'PY'
#!/usr/bin/env python3
import boto3, json, time, os
from botocore.exceptions import ClientError

REGION = os.environ.get("AWS_REGION", "us-east-1")
ec2 = boto3.client('ec2', region_name=REGION)
autoscaling = boto3.client('autoscaling', region_name=REGION)
elbv2 = boto3.client('elbv2', region_name=REGION)

state = json.load(open('infra/state.json'))

backend_id = state.get('backend_instance_id')
if not backend_id:
    raise SystemExit("backend_instance_id missing in infra/state.json")

ami_name = f"resume-backend-ami-{int(time.time())}"
print("Creating AMI from instance", backend_id)
resp = ec2.create_image(InstanceId=backend_id, Name=ami_name, NoReboot=True)
ami_id = resp['ImageId']
print("AMI created:", ami_id)

print("Waiting for AMI to become available...")
waiter = ec2.get_waiter('image_available')
waiter.wait(ImageIds=[ami_id], WaiterConfig={'Delay':15, 'MaxAttempts':40})
print("AMI available:", ami_id)

lt_name = f"resume-lt-{int(time.time())}"
lt_resp = ec2.create_launch_template(LaunchTemplateName=lt_name,
    LaunchTemplateData={'ImageId': ami_id, 'InstanceType': state.get('instance_type', 't3.micro'),
                        'KeyName': state.get('key_name', '') , 'SecurityGroupIds':[state['security_group_id']]})
lt_id = lt_resp['LaunchTemplate']['LaunchTemplateId']
print("Launch Template:", lt_id)

tg_name = f"resume-tg-{int(time.time())}"
vpc_id = state['vpc_id']
tg = elbv2.create_target_group(Name=tg_name, Protocol='HTTP', Port=5000, VpcId=vpc_id, TargetType='instance', HealthCheckProtocol='HTTP', HealthCheckPath='/health')
tg_arn = tg['TargetGroups'][0]['TargetGroupArn']
print("Target Group:", tg_arn)

alb_name = f"resume-alb-{int(time.time())}"
subnets = state['subnets']
alb = elbv2.create_load_balancer(Name=alb_name, Subnets=subnets, SecurityGroups=[state['security_group_id']])
alb_arn = alb['LoadBalancers'][0]['LoadBalancerArn']
print("ALB:", alb_arn)

listener = elbv2.create_listener(LoadBalancerArn=alb_arn, Protocol='HTTP', Port=80,
    DefaultActions=[{'Type':'forward','TargetGroupArn':tg_arn}])
print("Listener created")

asg_name = f"resume-asg-{int(time.time())}"
autoscaling.create_auto_scaling_group(AutoScalingGroupName=asg_name,
    LaunchTemplate={'LaunchTemplateId': lt_id},
    MinSize=1, MaxSize=3, DesiredCapacity=1,
    VPCZoneIdentifier=",".join(subnets),
    TargetGroupARNs=[tg_arn])
print("ASG created:", asg_name)

state.update({'ami_id': ami_id, 'launch_template_id': lt_id, 'target_group_arn': tg_arn, 'alb_arn': alb_arn, 'asg_name': asg_name})
with open('infra/state.json','w') as f: json.dump(state,f,indent=2)
print("Updated infra/state.json. Done.")
PY
