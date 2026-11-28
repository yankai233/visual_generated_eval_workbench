---
license: cc-by-nc-3.0
task_categories:
- image-text-to-image
language:
- en
pretty_name: VIB
size_categories:
- 1K<n<10K
---

# *How Well Do Models Follow Visual Instructions?* VIBE: A Systematic Benchmark for Visual Instruction-Driven Image Editing

[![Paper](https://img.shields.io/badge/Paper-arXiv-red)](https://arxiv.org/abs/2510.24514) [![Project Page](https://img.shields.io/badge/Project-Page-blue)](https://vibe-benchmark.github.io/) [![GitHub](https://img.shields.io/badge/GitHub-Repo-black?logo=github)](https://github.com/hwanyu112/VIBE-Benchmark)

<div align='center'>
    <img src="asset/task.png" width="400" alt="VIBE Task Overview">
</div>

## 📖 Dataset Overview

**VIBE (Visual Instruction Benchmark for Image Editing)** is a systematic benchmark designed to evaluate how well multimodal models follow visual instructions for image editing tasks.

Unlike traditional textual instruction-guided editing benchmarks, VIBE emphasizes **visual instructions**, requiring models to understand spatial grounding, structural constraints, and causal reasoning.

The dataset comprises **1,034 samples** across **10 tasks**, organized into a three-level hierarchy that reflects increasing interaction and reasoning complexity.

### 📂 Benchmark Structure

<div align='center'>
  <img src="asset/overview.png" width="800" alt="VIBE Structure">
</div>

| Level | Role | Focus | Tasks |
| :--- | :--- | :--- | :--- |
| **Level 1: Deictic** | *Selector* | Spatial Grounding | Addition (AD), Removal (RM), Replacement (RP), Translation (TR)|
| **Level 2: Morphological** | *Blueprint* | Structural Constraints | Pose Control (PC), Reorientation (RO), Draft Instantiation (DI) |
| **Level 3: Causal** | *Catalyst* | Causal Reasoning | Light Control (LC), Flow Simulation (FS), Billiards (BI) |

## 🚀 How to Use

### Downloading the Dataset

The dataset follows a directory-based structure. You can download the files directly using the Hugging Face CLI:

```bash
# Install CLI if not already installed
pip install -U "huggingface_hub[cli]"

# Download the specific folder to your local machine
huggingface-cli download VIBE-Benchmark/VIBE-Benchmark --local-dir ./VIBE-Benchmark-Dataset --repo-type dataset
```

After downloading, the directory structure should look like this:

```
VIBE-Benchmark-Dataset/
├── Tasks/
│   ├── Level-1-Deictic/
│   ├── Level-2-Morphological/
│   └── Level-3-Causal/
├── Common_Corpus/
│   ├── animation/
│   ├── real-world/
│   └── sketch/
```

### Running Inference & Evaluation

The evaluation scripts and scoring pipelines are provided on our GitHub repository.

To run the benchmark:

1. Clone the code: `git clone https://github.com/hwanyu112/VIBE-Benchmark.git`

2. Point the evaluation script to your downloaded dataset path.

3. Follow the instructions in the [GitHub README](https://github.com/hwanyu112/VIBE-Benchmark).

## 🏆 Leaderboard

Current model performance and leaderboards are maintained on our [Project Page](https://vibe-benchmark.github.io/).

<div align='center'> <img src="asset/leaderboard.png" width="800" alt="Leaderboard"> </div>

## 📜 License & Usage Policy

The VIBE Benchmark, including the provided code, dataset images, and model result images, is available for Academic Research Purposes Only. Commercial usage is strictly prohibited.

Note on Copyright: The images in this dataset are collected from various sources. While we have made efforts to filter inappropriate content, if you find any image that infringes on your copyright or privacy, please contact the authors. We will take appropriate action to address valid concerns. Do not use these images for commercial products without verifying the original license.

## 📄 Citation

If you find VIBE useful in your research, please consider citing:

```bibtex
@article{vibe-benchmark,
  title={How Well Do Models Follow Visual Instructions? VIBE: A Systematic Benchmark for Visual Instruction-Driven Image Editing},
  author={Your Name and Others},
  journal={arXiv preprint},
  year={2026}
}
```