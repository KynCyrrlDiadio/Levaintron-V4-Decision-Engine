#!/bin/bash
# Start Levaintron LLM training in background
# Uses GPU 1 to leave GPU 0 free for other work

# Get the directory where this script is located
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"

echo "=============================================="
echo "Levaintron LLM Background Training"
echo "=============================================="

MODEL_SIZE="${1:-20M}"
STEPS="${2:-10000}"
GPU="${3:-1}"

echo "Model Size: $MODEL_SIZE"
echo "Training Steps: $STEPS"
echo "Using GPU: $GPU"
echo "Project Root: $PROJECT_ROOT"
echo ""

# Create directories
MODEL_DIR="$PROJECT_ROOT/Application_env/ai_orchestrator/models/llm_${MODEL_SIZE}"
DATA_DIR="$SCRIPT_DIR/data"
mkdir -p "$MODEL_DIR"
mkdir -p "$DATA_DIR"

# Check if training data exists
DATA_FILE="$DATA_DIR/training_corpus.txt"
if [ ! -f "$DATA_FILE" ]; then
    echo "No training data found. Creating sample reasoning data..."
    cd "$SCRIPT_DIR"
    python create_training_data.py
fi

# Start training in background
echo "Starting training in background..."
echo "Logs: $MODEL_DIR/training.log"
echo ""

cd "$SCRIPT_DIR"
nohup python train.py \
    --size $MODEL_SIZE \
    --data "$DATA_FILE" \
    --steps $STEPS \
    --batch-size 8 \
    --gpu $GPU \
    > "$MODEL_DIR/stdout.log" 2>&1 &

TRAIN_PID=$!
echo $TRAIN_PID > "$MODEL_DIR/training.pid"

echo "Training PID: $TRAIN_PID"
echo ""
echo "Training started! Monitor with:"
echo "  tail -f $MODEL_DIR/training.log"
echo ""
echo "Stop training with:"
echo "  kill \$(cat $MODEL_DIR/training.pid)"
