#!/bin/sh
# Copies the app to the Kindle and installs it: ./deploy.sh KINDLE_IP
set -e
IP=${1:?Usage: ./deploy.sh KINDLE_IP}
cd "$(dirname "$0")"
scp -O -r -P 2022 kindle-spotify "root@$IP:/root/"
ssh -p 2022 "root@$IP" 'sh /root/kindle-spotify/install.sh && killall home'
