"""
Fine-tunes distilbert-base-uncased with a LoRA adapter (via Hugging Face
peft) for 3-class claim/evidence stance classification:
SUPPORTS / REFUTES / NEUTRAL.

Trained on a class-balanced subset of CLIMATE-FEVER (see prepare_data.py).
LoRA only trains a small set of low-rank adapter weights on top of the
frozen DistilBERT base, which is what makes fine-tuning practical here
on 2 CPU cores with no GPU.

v2 tuning changes vs. the first run (52.5% test accuracy / 0.527 macro F1):
  - more training: 3 -> 6 epochs (loss was still dropping at epoch 3)
  - bigger adapter: LoRA rank 8 -> 16, alpha 16 -> 32, and LoRA now also
    touches k_lin/out_lin (all 4 attention projections, not just q/v) so
    it has more capacity to actually fit the task
  - longer inputs: max_length 96 -> 128 (CLIMATE-FEVER evidence sentences
    were getting truncated at 96 tokens, losing information)
  - added a warmup ratio so the higher-capacity adapter doesn't get a
    too-aggressive first few updates
"""
import time

import numpy as np
import pandas as pd
import torch
from datasets import Dataset
from peft import LoraConfig, TaskType, get_peft_model
from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    DataCollatorWithPadding,
    Trainer,
    TrainingArguments,
)

MODEL_NAME = "distilbert-base-uncased"
LABELS = ["SUPPORTS", "REFUTES", "NEUTRAL"]
LABEL2ID = {l: i for i, l in enumerate(LABELS)}
ID2LABEL = {i: l for i, l in enumerate(LABELS)}


def load_split(path: str) -> Dataset:
    df = pd.read_csv(path)
    df["label"] = df["label"].map(LABEL2ID)
    return Dataset.from_pandas(df[["claim", "evidence", "label"]], preserve_index=False)


def main():
    t0 = time.time()
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)

    def tokenize(batch):
        return tokenizer(
            batch["claim"], batch["evidence"],
            truncation=True, max_length=128, padding=False,
        )

    train_ds = load_split("data/train.csv").map(tokenize, batched=True)
    val_ds = load_split("data/val.csv").map(tokenize, batched=True)
    test_ds = load_split("data/test.csv").map(tokenize, batched=True)

    base_model = AutoModelForSequenceClassification.from_pretrained(
        MODEL_NAME, num_labels=3, id2label=ID2LABEL, label2id=LABEL2ID,
    )

    lora_config = LoraConfig(
        task_type=TaskType.SEQ_CLS,
        r=16,
        lora_alpha=32,
        lora_dropout=0.1,
        target_modules=["q_lin", "k_lin", "v_lin", "out_lin"],  # all 4 attention projections
    )
    model = get_peft_model(base_model, lora_config)
    model.print_trainable_parameters()

    collator = DataCollatorWithPadding(tokenizer=tokenizer)

    def compute_metrics(eval_pred):
        logits, labels = eval_pred
        preds = np.argmax(logits, axis=-1)
        acc = accuracy_score(labels, preds)
        macro_f1 = f1_score(labels, preds, average="macro")
        return {"accuracy": acc, "macro_f1": macro_f1}

    args = TrainingArguments(
        output_dir="runs/stance-distilbert-lora-v2",
        num_train_epochs=6,
        per_device_train_batch_size=16,
        per_device_eval_batch_size=32,
        learning_rate=1.5e-4,
        weight_decay=0.01,
        eval_strategy="epoch",
        save_strategy="epoch",
        load_best_model_at_end=True,
        metric_for_best_model="macro_f1",
        logging_steps=20,
        report_to=[],
        dataloader_num_workers=2,
    )

    trainer = Trainer(
        model=model,
        args=args,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        data_collator=collator,
        compute_metrics=compute_metrics,
    )

    trainer.train()

    print("\n=== TEST SET EVALUATION ===")
    test_results = trainer.evaluate(test_ds, metric_key_prefix="test")
    print(test_results)

    preds = trainer.predict(test_ds)
    y_pred = np.argmax(preds.predictions, axis=-1)
    y_true = preds.label_ids
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=[0, 1, 2]
    )
    print("\nPer-class metrics:")
    for i, label in enumerate(LABELS):
        print(f"  {label:10s} precision={precision[i]:.3f} recall={recall[i]:.3f} f1={f1[i]:.3f} support={support[i]}")

    model.save_pretrained("adapter")
    tokenizer.save_pretrained("adapter")

    elapsed = time.time() - t0
    print(f"\nTotal time: {elapsed/60:.1f} min")

    with open("results.txt", "w") as f:
        f.write(f"test_accuracy={test_results['test_accuracy']:.4f}\n")
        f.write(f"test_macro_f1={test_results['test_macro_f1']:.4f}\n")
        f.write(f"train_time_min={elapsed/60:.1f}\n")
        for i, label in enumerate(LABELS):
            f.write(f"{label}: precision={precision[i]:.3f} recall={recall[i]:.3f} f1={f1[i]:.3f} support={support[i]}\n")


if __name__ == "__main__":
    main()
