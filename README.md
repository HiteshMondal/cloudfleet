# CloudFleet

Users -> ALB -> web tier (nginx, public subnets) or, for /api/*, app tier (Flask, private subnets) -> RDS PostgreSQL (private subnets).


## Run locally (sample data, no AWS needed)

Install once (Ubuntu or WSL):

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip
```

Install once (Fedora / Red Hat based):

```bash
sudo dnf install -y python3 python3-pip
```

Set up and run:

```bash
cd ~/cloudfleet
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
python backend/app.py
```

Open http://localhost:8000 (the same as http://127.0.0.1:8000). Press Ctrl+C to stop.
On your computer the dashboard shows sample data, so no AWS account is needed.

Next time, only the `cd`, `source` and `python` lines are needed.

## Deploy to AWS

### Step 1: Install the tools

Install the tools once (Ubuntu / Debian):

```bash
sudo apt install -y zip unzip curl
curl https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip -o /tmp/awscliv2.zip
unzip -q /tmp/awscliv2.zip -d /tmp
sudo /tmp/aws/install
aws configure   # enter your access key, secret key and ap-south-1
```

Install the tools once (Fedora / Red Hat based):

```bash
sudo dnf install -y zip unzip curl
curl https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip -o /tmp/awscliv2.zip
unzip -q /tmp/awscliv2.zip -d /tmp
sudo /tmp/aws/install
aws configure   # enter your access key, secret key and ap-south-1
```

### Step 2: Deploy

Deploy, allowing access only from your own IP address:

```bash
cd ~/cloudfleet
chmod +x deploy.sh destroy.sh
./deploy.sh "$(curl -s https://checkip.amazonaws.com)/32"
```

Open the URL it prints once the servers pass their health checks.
If your IP address changes, run the deploy command again.

### Step 3: Wait for AWS to finish

```text
Waiting for changeset to be created..
Waiting for stack create/update to complete
```

The first line means AWS is listing what it has to build. The second means AWS is building it. Nothing more is printed until it finishes, so it can look frozen.

The **first deployment usually takes about 15 to 25 minutes**. Most of that is the database, which is created with a standby copy in a second zone. The app servers can only start after the database is ready.

To watch progress, open a second terminal:

```bash
aws cloudformation describe-stack-events --stack-name cloudfleet --region ap-south-1 \
  --query "StackEvents[:10].[LogicalResourceId,ResourceStatus,ResourceStatusReason]" \
  --output table --no-cli-pager
```

- `CREATE_IN_PROGRESS` or `UPDATE_IN_PROGRESS`: still working, please wait.
- `CREATE_COMPLETE` or `UPDATE_COMPLETE` for `cloudfleet`: finished.
- `FAILED` or `ROLLBACK`: something went wrong. The reason is in the last column of the earliest `FAILED` row.

Pressing Ctrl+C only stops the waiting. AWS carries on building.

If the **first** deployment fails, delete the failed stack before trying again:

```bash
aws cloudformation delete-stack --stack-name cloudfleet --region ap-south-1
aws cloudformation wait stack-delete-complete --stack-name cloudfleet --region ap-south-1
```

For faster and cheaper **testing**, change `MultiAZ: true` to `MultiAZ: false` in `infra/template.yaml` before deploying. You lose the standby database, so keep `true` for real use. If the error mentions free tier limits, also change `BackupRetentionPeriod: 7` to `1`.

### Step 4: Open the website

Locally you use http://127.0.0.1:8000. On AWS you use the load balancer's address, which `deploy.sh` prints as its last line. It looks like this:

```text
http://xxxxxxxx-123456789.ap-south-1.elb.amazonaws.com
```

Copy it into your browser. Type `http://` (not `https://`) and no port number.

To get the address again:

```bash
aws cloudformation describe-stacks --stack-name cloudfleet --region ap-south-1 \
  --query "Stacks[0].Outputs[0].OutputValue" --output text --no-cli-pager
```

Or in the AWS Console: select the Mumbai region, then CloudFormation > cloudfleet > Outputs > Url.

| Problem | What to do |
|---|---|
| Page keeps loading, then times out | Your IP address is not the allowed one. Turn off any VPN, then run the deploy command again. |
| Error 502 or 503 | The servers are still starting. Wait about 5 minutes and refresh. |
| "Could not load infrastructure" | Wait a few minutes. If it stays, check the app servers in EC2 and read `/var/log/cloud-init-output.log` using Session Manager. |

## Security
- The database accepts connections only from the app security group; its password lives in Secrets Manager.
- The dashboard has no login. Access is limited to the IP you pass in, so keep it narrow.
- Traffic is HTTP. Before real use, add a domain, an ACM certificate, an HTTPS listener and sign-in.

## Cost and cleanup

The NAT gateway, load balancer, database and servers bill while running.
To delete everything the project created:

```bash
./destroy.sh
```

If you deployed to another region, pass it: `./destroy.sh ap-south-2`.
Your AWS access key is not removed.