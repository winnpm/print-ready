#!/bin/bash
# EC2 user data for Ubuntu 24.04 or later (spec 09): Docker from Docker's own repository, 4 GiB swap, the app folder.
# Runs once, as root, on the first boot. Progress: /var/log/cloud-init-output.log
# Safe to run again by hand (sudo bash first-boot.sh), for example after growing the disk.
set -euxo pipefail
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y ca-certificates curl rsync
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker
usermod -aG docker ubuntu

# 2 GiB of memory is tight while checking or slicing a big model: swap catches the peaks.
# Only with room to spare: the images and their build need about 8 GB of the disk.
free_gb=$(df --output=avail -BG / | tail -1 | tr -dc '0-9')
if [ ! -f /swapfile ] && [ "$free_gb" -lt 12 ]; then
  echo "Only ${free_gb} GB free: skipping swap. Grow the disk to 20 GB and run this script again." >&2
elif [ ! -f /swapfile ]; then
  fallocate -l 4G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
echo 'vm.swappiness=10' > /etc/sysctl.d/90-printready.conf
sysctl --system

mkdir -p /opt/printready
chown ubuntu:ubuntu /opt/printready
