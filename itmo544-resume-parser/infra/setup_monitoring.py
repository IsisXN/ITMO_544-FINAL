cat > infra/setup_monitoring.py <<'PY'
#!/usr/bin/env python3
import boto3, json, os
state = json.load(open('infra/state.json'))
REGION = os.environ.get('AWS_REGION','us-east-1')
cw = boto3.client('cloudwatch', region_name=REGION)
sns = boto3.client('sns', region_name=REGION)
email = os.environ.get('ALARM_EMAIL')
if not email:
    print("Set ALARM_EMAIL env var to receive alarm emails.")
    raise SystemExit("ALARM_EMAIL not set")

topic = sns.create_topic(Name='ResumeAlerts')
topic_arn = topic['TopicArn']
sns.subscribe(TopicArn=topic_arn, Protocol='email', Endpoint=email)
print("Subscribed", email, "to", topic_arn)

instance_id = state.get('backend_instance_id')
if instance_id:
    cw.put_metric_alarm(AlarmName='ResumeBackendHighCPU',
        MetricName='CPUUtilization', Namespace='AWS/EC2',
        Statistic='Average', Period=300, EvaluationPeriods=1, Threshold=70,
        ComparisonOperator='GreaterThanThreshold',
        Dimensions=[{'Name':'InstanceId','Value':instance_id}],
        AlarmActions=[topic_arn])
    print("Created alarm for instance", instance_id)
state['sns_topic'] = topic_arn
with open('infra/state.json','w') as f: json.dump(state, f, indent=2)
print("Monitoring setup complete.")
PY
