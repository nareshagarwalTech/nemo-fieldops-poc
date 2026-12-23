#!/bin/bash
# Runs on the GPU machine: both servers one after the other, then the hosted service for latency only.
# Results go to the session bucket after every part, so a machine that reaches its time limit loses little.
set -euo pipefail
ROOT=/opt/session
BUCKET=$(cat $ROOT/bucket)
cd $ROOT
python3 -m venv venv && venv/bin/pip install -q httpx==0.28.1
save() { aws s3 cp --recursive --quiet "$ROOT/results" "s3://$BUCKET/results/"; }
load() { venv/bin/python load.py --prompts prompts.jsonl.gz --out results "$@"; }
for server in vllm nim; do
  ./serve.sh $server; save
  load --name $server --url http://127.0.0.1:8000/v1; save
  load --name $server --url http://127.0.0.1:8000/v1 --shared-prefix --runs 1; save
  WARM=true ./serve.sh $server; save   # the same start with the weights already on disk
  docker rm -f server >/dev/null
done
NVIDIA_API_KEY=$(aws secretsmanager get-secret-value --region us-east-2 --secret-id "$(cat $ROOT/secret-name)" \
  --query SecretString --output text)
export NVIDIA_API_KEY
# The free key allows about 40 requests a minute, so only one request at a time: latency, never throughput.
load --name hosted --url https://integrate.api.nvidia.com/v1 --key-variable NVIDIA_API_KEY --concurrency 1 --runs 1
save
echo done > results/DONE; save
