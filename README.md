# CloudFleet

Users -> ALB -> web tier (nginx, public subnets) or, for /api/*, app tier (Flask, private subnets) -> RDS PostgreSQL (private subnets).

## Preview locally (sample data)
    cd backend && pip install -r requirements.txt && DEMO=1 python app.py
Open http://localhost:8000

## Deploy to AWS
Needs AWS CLI credentials, bash and zip (AWS CloudShell has all three).
Find your computer's public IP at https://checkip.amazonaws.com, then:

    ./deploy.sh 203.0.113.5/32

The script prints the dashboard URL. Allow several minutes after it finishes for servers to pass health checks.

## Security
- The database accepts connections only from the app security group; its password lives in Secrets Manager.
- The dashboard has no login. Access is limited to the IP you pass in, so keep it narrow.
- Traffic is HTTP. Before real use, add a domain, an ACM certificate, an HTTPS listener and sign-in.

## Cost and cleanup
NAT gateway, ALB, Multi-AZ RDS and four EC2 instances bill while running.
    aws cloudformation delete-stack --stack-name cloudfleet --region ap-south-1
A final database snapshot and the code bucket remain; delete them by hand.
