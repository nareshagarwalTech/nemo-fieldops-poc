#!/bin/bash
# Start one server on the GPU machine and time how long it takes to be ready.  usage: serve.sh nim|vllm
# Same checkpoint, same precision (the 4-bit weights run through W4A16 kernels, because this card has no 4-bit float
# cores), same context length and same parsers for both.
set -euo pipefail
WHICH=$1
ROOT=/opt/session
MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
NIM_IMAGE=nvcr.io/nim/nvidia/nemotron-3.5-lightning-30b-a3b:2.0.9-variant
VLLM_IMAGE=vllm/vllm-openai:v0.27.1
CHECKPOINT=nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4
FLAGS="--reasoning-parser nemotron_v3 --enable-auto-tool-choice --tool-call-parser qwen3_coder --max-model-len 32768"
mkdir -p "$ROOT/results" "$ROOT/nim-cache" "$ROOT/hf-cache"
chmod -R g+rwX "$ROOT/nim-cache"
docker rm -f server >/dev/null 2>&1 || true

# The key goes from Secrets Manager into this shell and the container's environment, never into a file or a log.
NGC_API_KEY=$(aws secretsmanager get-secret-value --region us-east-2 --secret-id "$(cat $ROOT/secret-name)" \
  --query SecretString --output text)
export NGC_API_KEY

pull_started=$(date +%s)
if [ "$WHICH" = nim ]; then
  echo "$NGC_API_KEY" | docker login nvcr.io --username '$oauthtoken' --password-stdin >/dev/null
  docker pull -q "$NIM_IMAGE"
  docker run --rm --gpus=all -e NGC_API_KEY "$NIM_IMAGE" list-model-profiles | tee "$ROOT/results/nim-profiles.txt"
else
  docker pull -q "$VLLM_IMAGE"
fi
pulled=$(date +%s)

if [ "$WHICH" = nim ]; then
  # NIM_PROFILE comes from the list above: the one-GPU W4A16 profile. Unset lets NIM choose by free memory.
  docker run -d --name server --gpus=all --shm-size=16g -p 127.0.0.1:8000:8000 -e NGC_API_KEY \
    ${NIM_PROFILE:+-e NIM_MODEL_PROFILE=$NIM_PROFILE} -e NIM_SERVED_MODEL_NAME=$MODEL \
    -e NIM_PASSTHROUGH_ARGS="$FLAGS" -v "$ROOT/nim-cache:/opt/nim/.cache" "$NIM_IMAGE" >/dev/null
else
  docker run -d --name server --gpus=all --ipc=host -p 127.0.0.1:8000:8000 \
    -v "$ROOT/hf-cache:/root/.cache/huggingface" "$VLLM_IMAGE" --model $CHECKPOINT --served-model-name $MODEL \
    --quantization modelopt_fp4 $FLAGS >/dev/null
fi
for _ in $(seq 1 360); do
  curl -sf http://127.0.0.1:8000/v1/models >/dev/null && break
  docker ps -q -f name=server | grep -q . || { docker logs --tail 60 server; exit 1; }
  sleep 5
done
curl -sf http://127.0.0.1:8000/v1/models >/dev/null || { docker logs --tail 60 server; exit 1; }
ready=$(date +%s)
echo "{\"server\": \"$WHICH\", \"warm_cache\": ${WARM:-false}, \"pull_seconds\": $((pulled - pull_started)), \"start_seconds\": $((ready - pulled))}" \
  | tee -a "$ROOT/results/startup.jsonl"
docker logs server 2>&1 | grep -iE "version|kernel|profile|quantiz|KV cache" | head -40 > "$ROOT/results/$WHICH-startup.txt" || true
nvidia-smi --query-gpu=name,driver_version,memory.total,memory.used --format=csv > "$ROOT/results/$WHICH-gpu.csv"
