import hmac, ipaddress, json, os, time
from flask import Blueprint, jsonify, request, current_app

E = os.environ.get
DEMO = not E("VPC_ID")
bp = Blueprint("admin", __name__)

def aws(name):
    import boto3
    return boto3.client(name, region_name=E("AWS_REGION", "ap-south-1"))

def sql(query, args=()):
    import psycopg2
    s = json.loads(aws("secretsmanager").get_secret_value(SecretId=E("DB_SECRET"))["SecretString"])
    con = psycopg2.connect(host=E("DB_HOST"), dbname="cloudfleet", user=s["username"],
                           password=s["password"], sslmode="require", connect_timeout=5)
    try:
        with con, con.cursor() as c:
            c.execute("CREATE TABLE IF NOT EXISTS audit(at timestamptz DEFAULT now(), ip text, action text)")
            c.execute(query, args)
            return c.fetchall() if c.description else []
    finally:
        con.close()

def asg_name(tier):
    return E({"web": "WEB_ASG", "app": "APP_ASG"}[tier])

def state():
    if DEMO:
        return dict(asg=[dict(tier=t, min=2, desired=2, max=4) for t in ("web", "app")],
                    rules=[dict(cidr="203.0.113.5/32", removable=True)],
                    snapshots=[dict(id="cf-demo", status="available")],
                    alarms=[dict(name="cloudfleet-db-high-cpu", threshold=80)], log=[])
    groups = aws("autoscaling").describe_auto_scaling_groups(
        AutoScalingGroupNames=[asg_name("web"), asg_name("app")])["AutoScalingGroups"]
    sg = aws("ec2").describe_security_groups(GroupIds=[E("ALB_SG")])["SecurityGroups"][0]
    snaps = aws("rds").describe_db_snapshots(DBInstanceIdentifier=E("DB_ID"), SnapshotType="manual")["DBSnapshots"]
    alarms = aws("cloudwatch").describe_alarms(AlarmNamePrefix=E("STACK") + "-")["MetricAlarms"]
    try:
        log = [[r[0].isoformat(), r[1], r[2]] for r in sql("SELECT at,ip,action FROM audit ORDER BY at DESC LIMIT 20")]
    except Exception:
        current_app.logger.exception("audit read failed")
        log = []
    return dict(
        asg=[dict(tier="web" if g["AutoScalingGroupName"] == asg_name("web") else "app",
                  min=g["MinSize"], desired=g["DesiredCapacity"], max=g["MaxSize"]) for g in groups],
        rules=[dict(cidr=r["CidrIp"], removable=r.get("Description") == "cloudfleet-admin")
               for p in sg["IpPermissions"] for r in p["IpRanges"]],
        snapshots=[dict(id=s.get("DBSnapshotIdentifier"), status=s["Status"]) for s in snaps],
        alarms=[dict(name=a["AlarmName"], threshold=a["Threshold"]) for a in alarms], log=log)

def run(action, item, value):
    if action == "scale":
        low, want, high = map(int, value.split(","))
        if not 2 <= low <= want <= high <= 6:
            raise ValueError("Use min,desired,max with 2 <= min <= desired <= max <= 6")
        aws("autoscaling").update_auto_scaling_group(
            AutoScalingGroupName=asg_name(item), MinSize=low, DesiredCapacity=want, MaxSize=high)
    elif action == "replace":
        aws("autoscaling").terminate_instance_in_auto_scaling_group(
            InstanceId=item, ShouldDecrementDesiredCapacity=False)
    elif action == "refresh":
        aws("autoscaling").start_instance_refresh(
            AutoScalingGroupName=asg_name(item), Preferences={"MinHealthyPercentage": 50, "InstanceWarmup": 300})
    elif action in ("allow", "revoke"):
        net = ipaddress.ip_network(value if action == "allow" else item)
        if net.version != 4 or net.prefixlen < 24:
            raise ValueError("Use an IPv4 range from /24 to /32")
        if action == "revoke" and not any(r["cidr"] == item and r["removable"] for r in state()["rules"]):
            raise ValueError("Only rules added here can be deleted")
        ip_range = {"CidrIp": str(net)}
        if action == "allow":
            ip_range["Description"] = "cloudfleet-admin"
        ec2 = aws("ec2")
        call = ec2.authorize_security_group_ingress if action == "allow" else ec2.revoke_security_group_ingress
        call(GroupId=E("ALB_SG"), IpPermissions=[dict(IpProtocol="tcp", FromPort=80, ToPort=80, IpRanges=[ip_range])])
    elif action == "snapshot":
        aws("rds").create_db_snapshot(DBSnapshotIdentifier=f"cf-{int(time.time())}", DBInstanceIdentifier=E("DB_ID"))
    elif action == "delsnap":
        aws("rds").delete_db_snapshot(DBSnapshotIdentifier=item)
    elif action == "reboot":
        aws("rds").reboot_db_instance(DBInstanceIdentifier=E("DB_ID"), ForceFailover=True)
    elif action == "threshold":
        cw = aws("cloudwatch")
        old = cw.describe_alarms(AlarmNames=[item])["MetricAlarms"][0]
        keys = "AlarmName Namespace MetricName Dimensions Statistic Period EvaluationPeriods ComparisonOperator TreatMissingData".split()
        cw.put_metric_alarm(Threshold=float(value), **{k: old[k] for k in keys if k in old})
    else:
        raise ValueError("Unknown action")

@bp.post("/api/admin/<action>")
def admin(action):
    token = E("ADMIN_TOKEN", "")
    sent = request.headers.get("X-Admin-Token", "")
    if not DEMO and not (token and hmac.compare_digest(sent.encode(), token.encode())):
        return jsonify(error="Wrong admin token"), 401
    try:
        if action == "state":
            return jsonify(state())
        if DEMO:
            return jsonify(message="Demo: nothing was changed.")
        body = request.get_json()
        item, value = str(body.get("id", "")), str(body.get("value", ""))
        run(action, item, value)
    except Exception as err:
        current_app.logger.exception("admin action failed")
        return jsonify(error=str(err)), 400
    try:
        ip = request.headers.get("X-Forwarded-For", "").split(",")[-1].strip()
        sql("INSERT INTO audit(ip,action) VALUES(%s,%s)", (ip, f"{action} {item} {value}"))
    except Exception:
        current_app.logger.exception("audit write failed")
    return jsonify(message="Request accepted. AWS may take a few minutes to apply it.")
