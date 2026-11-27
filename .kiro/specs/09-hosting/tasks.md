# Tasks: Hosting

- [x] 1. App hardening: last-hop client address, heavy-work gate, daily idle cleanup, slicer in health; tests.
  _Requirements: 2.2, 2.4, 2.5, 4.3_
- [x] 2. Production images (backend and frontend `prod` stages), `docker-compose.prod.yml`, `Caddyfile`; run the prod
  stack locally behind Caddy and pass the e2e tests through it. _Requirements: 1, 2.1, 2.3, 4.2, 4.5, 4.6_
- [x] 3. `deploy/first-boot.sh`, `deploy/deploy.sh`, `deploy/check.sh`, `deploy/README.md` (the console guide).
  _Requirements: 3, 4.1, 4.4, 5_
- [ ] 4. Author, in the AWS console: create the account (free plan), budget alert, key pair, security group, launch
  the instance, Elastic IP. Then send the host address.
- [ ] 5. Deploy, run `deploy/check.sh` on the public address, and put the URL in the README and steering.
