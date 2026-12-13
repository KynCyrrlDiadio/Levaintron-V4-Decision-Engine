#!/bin/bash
# Levaintron LLM Training v2 - Enhanced with Conversational Data
# Trains a 100M parameter model with richer training data

set -e

MODEL_SIZE="${1:-100M}"
STEPS="${2:-15000}"
GPU="${3:-1}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
MODEL_DIR="$PROJECT_ROOT/Application_env/ai_orchestrator/models/llm_${MODEL_SIZE}"

echo "=============================================="
echo "Levaintron LLM Training v2 - Enhanced"
echo "=============================================="
echo "Model Size: $MODEL_SIZE"
echo "Training Steps: $STEPS"
echo "Using GPU: $GPU"
echo "Project Root: $PROJECT_ROOT"
echo ""

# Create model directory
mkdir -p "$MODEL_DIR"

# Generate enhanced training data
echo "Generating enhanced training data v2..."
cd "$SCRIPT_DIR"
python3 create_training_data_v2.py

DATA_FILE="$SCRIPT_DIR/data/training_corpus_v2.txt"

if [ ! -f "$DATA_FILE" ]; then
    echo "Error: Training data not generated!"
    exit 1
fi

DATA_SIZE=$(wc -c < "$DATA_FILE")
echo "Training data: $DATA_SIZE bytes"
echo ""

# Start training
echo "Starting training..."
CUDA_VISIBLE_DEVICES=$GPU nohup python3 train.py \
    --size "$MODEL_SIZE" \
    --data "$DATA_FILE" \
    --steps "$STEPS" \
    --batch-size 4 \
    --lr 2e-4 \
    --gpu 0 \
    > "$MODEL_DIR/stdout.log" 2>&1 &

TRAIN_PID=$!
echo "$TRAIN_PID" > "$MODEL_DIR/training.pid"

echo ""
echo "Training PID: $TRAIN_PID"
echo ""
echo "Training started! Monitor with:"
echo "  tail -f $MODEL_DIR/training.log"
echo ""
echo "Stop training with:"
echo "  kill \$(cat $MODEL_DIR/training.pid)"
