import json, os, socket, time, datetime as dt
from flask import Flask, jsonify, request

DEMO = not os.getenv("VPC_ID")  # sample data unless on the AWS servers
E = os.environ.get
app = Flask(__name__, static_folder="../frontend", static_url_path="")

def aws(name):
    import boto3
    return boto3.client(name, region_name=E("AWS_REGION", "ap-south-1"))

@app.get("/")
def home():
    return app.send_static_file("index.html")

@app.get("/api/health")
def health():
    return jsonify(status="ok", server=socket.gethostname().split(".")[0])

def demo_infra():
    tiers = [("public", 1), ("app", 11), ("db", 21)]
    return dict(
        mode="demo", region="ap-south-1",
        vpc=dict(id="vpc-demo", cidr="10.20.0.0/16", state="available"),
        subnets=[dict(name=f"{t}-{z}", tier=t, cidr=f"10.20.{n+i}.0/24", az=f"ap-south-1{z}")
                 for t, n in tiers for i, z in enumerate("ab")],
        rules=[dict(group=g, port=p, source=s) for g, p, s in
               [("alb", 80, "your IP"), ("web", 80, "alb"), ("app", 8000, "alb"), ("db", 5432, "app")]],
        instances=[dict(id=f"i-demo-{t}-{z}", tier=t, az=f"ap-south-1{z}", state="running", ip=f"10.20.{n}.{20+i}")
                   for t, n in [("web", 1), ("app", 11)] for i, z in enumerate("ab")],
        db=dict(id="cloudfleet-db", engine="postgres", status="available", multi_az=True,
                public=False, encrypted=True, endpoint="demo.rds.local", size="db.t4g.micro, 20 GB", backups=7, restore="demo"),
        targets=[dict(tier=t, id=f"i-demo-{t}-{z}", health="healthy") for t in ("web", "app") for z in "ab"])

def live_infra():
    ec2, elb = aws("ec2"), aws("elbv2")
    flt = [{"Name": "vpc-id", "Values": [E("VPC_ID")]}]
    tag = lambda r, k: next((t["Value"] for t in r.get("Tags", []) if t["Key"] == k), "")
    v = ec2.describe_vpcs(VpcIds=[E("VPC_ID")])["Vpcs"][0]
    groups = ec2.describe_security_groups(Filters=flt)["SecurityGroups"]
    names = {g["GroupId"]: tag(g, "Tier") or g["GroupName"] for g in groups}
    rules = [dict(group=names[g["GroupId"]], port=p.get("FromPort", "all"), source=s)
             for g in groups for p in g["IpPermissions"]
             for s in [r["CidrIp"] for r in p["IpRanges"]] +
                      [names.get(r["GroupId"], r["GroupId"]) for r in p["UserIdGroupPairs"]]]
    d = aws("rds").describe_db_instances(DBInstanceIdentifier=E("DB_ID"))["DBInstances"][0]
    return dict(
        mode="live", region=E("AWS_REGION"),
        vpc=dict(id=v["VpcId"], cidr=v["CidrBlock"], state=v["State"]),
        subnets=[dict(name=tag(s, "Name"), tier=tag(s, "Tier"), cidr=s["CidrBlock"], az=s["AvailabilityZone"])
                 for s in ec2.describe_subnets(Filters=flt)["Subnets"]],
        rules=rules,
        instances=[dict(id=i["InstanceId"], tier=tag(i, "Tier"), az=i["Placement"]["AvailabilityZone"],
                        state=i["State"]["Name"], ip=i.get("PrivateIpAddress", ""))
                   for r in ec2.describe_instances(Filters=flt + [{"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}])["Reservations"] for i in r["Instances"]],
        db=dict(id=d["DBInstanceIdentifier"], engine=d["Engine"], status=d["DBInstanceStatus"],
                multi_az=d["MultiAZ"], public=d["PubliclyAccessible"], encrypted=d["StorageEncrypted"],
                endpoint=d.get("Endpoint", {}).get("Address", ""),
                size=f'{d["DBInstanceClass"]}, {d["AllocatedStorage"]} GB', backups=d["BackupRetentionPeriod"],
                restore=str(d.get("LatestRestorableTime", "not yet available"))),
        targets=[dict(tier=t, id=h["Target"]["Id"], health=h["TargetHealth"]["State"])
                 for t, arn in (("web", E("WEB_TG")), ("app", E("APP_TG")))
                 for h in elb.describe_target_health(TargetGroupArn=arn)["TargetHealthDescriptions"]])

@app.get("/api/infra")
def infra():
    return jsonify(demo_infra() if DEMO else live_infra())

@app.get("/api/metrics")
def metrics():
    hours = request.args.get("hours", 1, type=int)
    hours = hours if hours in (1, 6, 24) else 1
    specs = [("Web CPU", "%", "AWS/EC2", "CPUUtilization", "AutoScalingGroupName", "WEB_ASG", "Average"),
             ("App CPU", "%", "AWS/EC2", "CPUUtilization", "AutoScalingGroupName", "APP_ASG", "Average"),
             ("Database CPU", "%", "AWS/RDS", "CPUUtilization", "DBInstanceIdentifier", "DB_ID", "Average"),
             ("Requests", "", "AWS/ApplicationELB", "RequestCount", "LoadBalancer", "ALB_NAME", "Sum"),
             ("Response time", " ms", "AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer", "ALB_NAME", "Average"),
             ("Server errors", "", "AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", "LoadBalancer", "ALB_NAME", "Sum")]
    if DEMO:
        import math
        t = time.time() / 20
        return jsonify(series=[dict(name=s[0], unit=s[1], values=[0 if s[0] == "Server errors" else round(30 + 8*i + 12*math.sin(t + x/2 + i), 1)
                       for x in range(12)]) for i, s in enumerate(specs)],
                       alarms=[dict(name="unhealthy-app-hosts", state="OK"), dict(name="db-high-cpu", state="OK"), dict(name="app-5xx", state="OK"), dict(name="db-low-storage", state="OK")])
    queries = [dict(Id=f"m{i}", MetricStat=dict(Period=hours*300, Stat=st, Metric=dict(
        Namespace=ns, MetricName=m, Dimensions=[dict(Name=dim, Value=E(env))])))
        for i, (_, _, ns, m, dim, env, st) in enumerate(specs)]
    cw, now = aws("cloudwatch"), dt.datetime.now(dt.timezone.utc)
    res = cw.get_metric_data(MetricDataQueries=queries, StartTime=now - dt.timedelta(hours=hours),
                             EndTime=now, ScanBy="TimestampAscending")["MetricDataResults"]
    by_id = {r["Id"]: r["Values"] for r in res}
    for i, s in enumerate(specs):
        if s[0] == "Response time":
            by_id[f"m{i}"] = [v * 1000 for v in by_id.get(f"m{i}", [])]
        elif s[6] == "Sum":
            by_id[f"m{i}"] = by_id.get(f"m{i}") or [0]
    alarms = cw.describe_alarms(AlarmNamePrefix=E("STACK"))["MetricAlarms"]
    return jsonify(series=[dict(name=s[0], unit=s[1], values=by_id.get(f"m{i}", [])) for i, s in enumerate(specs)],
                   alarms=[dict(name=a["AlarmName"], state=a["StateValue"]) for a in alarms])

@app.post("/api/db-test")
def db_test():
    if DEMO:
        return jsonify(ok=True, ms=4.2, history=[dt.datetime.now(dt.timezone.utc).isoformat()], message="Demo result. No database was contacted.")
    try:
        import psycopg2
        secret = json.loads(aws("secretsmanager").get_secret_value(SecretId=E("DB_SECRET"))["SecretString"])
        start = time.time()
        con = psycopg2.connect(host=E("DB_HOST"), dbname="cloudfleet", user=secret["username"],
                               password=secret["password"], sslmode="require", connect_timeout=5)
        with con, con.cursor() as cur:
            cur.execute("CREATE TABLE IF NOT EXISTS checks(at timestamptz DEFAULT now())")
            cur.execute("INSERT INTO checks DEFAULT VALUES")
            cur.execute("SELECT count(*) FROM checks")
            count = cur.fetchone()[0]
            cur.execute("SELECT at FROM checks ORDER BY at DESC LIMIT 5")
            history = [row[0].isoformat() for row in cur.fetchall()]
        con.close()
        return jsonify(ok=True, history=history, ms=round((time.time() - start) * 1000, 1),
                       message=f"Read and write succeeded. {count} checks recorded.")
    except Exception:
        app.logger.exception("database check failed")
        return jsonify(ok=False, message="Database unreachable. Check the db security group and app logs."), 503

from admin import bp
app.register_blueprint(bp)
if __name__ == "__main__":
    app.run(port=8000)
