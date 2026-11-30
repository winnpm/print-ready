# Hosting PrintReady on AWS (free plan)

One t3.small instance in us-east-1 runs everything behind Caddy, at an address like
`https://3-91-12-34.sslip.io`. Expected cost from about Nov 30 2026 to Jan 29 2027 is about USD 42, which comes out of
the USD 100 sign-up credit, so nothing is charged. The reasons are in `.kiro/specs/09-hosting/design.md`.

The free plan closes the account when the credit runs out or after six months, whichever comes first. The budget
alert in step 2 warns you long before that.

You do steps 1 to 6 in the AWS and Anthropic consoles. Steps 7 and 8 run from this folder on your Mac.

## 1. Create the account
1. Go to <https://aws.amazon.com>, choose **Create an AWS account**, and pick the **Free plan** when asked.
2. Sign in to the console and set the region (top right) to **US East (N. Virginia) us-east-1**. Use this region
   for every step below.
3. Turn on MFA for the root user: **IAM → Security recommendations → Add MFA**.

## 2. Budget alert (before launching anything)
1. Open **Billing and Cost Management → Budgets → Create budget**.
2. Choose **Customize (advanced)**, then **Cost budget**. Set the period to **Monthly**, with a fixed amount of
   **USD 30**. The expected cost is about USD 21 a month.
3. Under **Budget scope → Advanced options → Charge types**, untick **Credits**. Otherwise the credit hides the
   spending and the alert never fires.
4. Add alerts: **Actual cost > 80%** and **Forecasted cost > 100%**, both to amwinpm@gmail.com.
5. You can see what is left of the credit any time under **Billing and Cost Management → Credits**.

## 3. Key pair (for SSH)
1. Open **EC2 → Key pairs → Create key pair**. Name it `printready`, choose type **ED25519** and format **.pem**.
2. On your Mac, move the downloaded key and protect it:
   ```sh
   mv ~/Downloads/printready.pem ~/.ssh/ && chmod 400 ~/.ssh/printready.pem
   ```

## 4. Launch the instance
Open **EC2 → Instances → Launch instances**:
- **Name:** `printready`
- **AMI:** Ubuntu Server 24.04 LTS, 64-bit (x86), the one marked *Free tier eligible*
- **Instance type:** `t3.small`
- **Key pair:** `printready`
- **Network settings → Edit**, then create a security group named `printready` with these rules:
  - SSH, port 22, source **My IP** (only you)
  - HTTPS, port 443, source **Anywhere** (0.0.0.0/0)
  - HTTP, port 80, source **Anywhere** (Caddy needs it to get the certificate and to redirect to HTTPS)
- **Storage:** 20 GiB, gp3
- **Advanced details:**
  - **Credit specification:** **Standard**. "Unlimited" can bill for extra CPU time.
  - **Metadata version:** V2 only (the default)
  - **User data:** paste the whole of `deploy/first-boot.sh`

Choose **Launch instance**. The first-boot set-up takes about 3 minutes.

## 5. A fixed address
1. Open **EC2 → Elastic IPs → Allocate Elastic IP address → Allocate**.
2. Select it, then **Actions → Associate Elastic IP address**, and pick the `printready` instance.
3. Note the address, e.g. `3.91.12.34`. The site address is the same with dashes plus `.sslip.io`:
   `3-91-12-34.sslip.io`.

## 6. Claude spending limit
In <https://console.anthropic.com>, open **Settings → Limits** and set a monthly spend limit you are happy with (for
example USD 10). The app's own caps (10 messages an hour and 20 a day per visitor, 150 a day in all) stay on as
well. Creating a separate API key just for the server is a good idea, so you can revoke it alone.

## 7. Deploy
```sh
cp deploy/env.production.example .env.production
# Edit .env.production: set SITE_ADDRESS (step 5) and ANTHROPIC_API_KEY (step 6).
deploy/deploy.sh 3.91.12.34 ~/.ssh/printready.pem
```
The first deploy builds both images on the server, which takes about 10 to 15 minutes on a t3.small. At the end,
the script checks the health endpoint and runs the end-to-end tests against the public address. Docker must be
running on your Mac for the tests.

To redeploy after a change, run the same command. Job data and the certificate are kept.

### If something was missed at launch
- **The user data was added after the first boot:** cloud-init runs it only once, so it never ran. Run it by hand:
  `scp deploy/first-boot.sh ubuntu@<ip>:/tmp/ && ssh ubuntu@<ip> sudo bash /tmp/first-boot.sh`
- **The disk is 8 GiB instead of 20:** in **EC2 → Volumes → Modify volume**, set it to 20, then on the server run
  `sudo growpart /dev/nvme0n1 1 && sudo resize2fs /dev/nvme0n1p1` and run `first-boot.sh` again to add the swap.
- **The site times out from outside:** the security group is missing the HTTP or HTTPS rule. Caddy retries the
  certificate by itself within a few minutes of the rule being added.

## 8. Useful commands
```sh
ssh -i ~/.ssh/printready.pem ubuntu@3.91.12.34
cd /opt/printready
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f --tail 100 backend
free -h        # memory and swap
df -h /        # disk
```
- **SSH stops working:** your home address probably changed. Edit the `printready` security group's SSH rule and
  set the source to **My IP** again.
- **The certificate doesn't come up:** check `docker compose -f docker-compose.prod.yml logs caddy`. Ports 80 and
  443 must be open to Anywhere.

## After judging (after Jan 29 2027)
1. Terminate the instance: **EC2 → Instances → Instance state → Terminate**. This also deletes its disk.
2. Release the Elastic IP: **EC2 → Elastic IPs → Actions → Release**. A kept IP keeps costing money.
3. Delete the budget, if you like.
