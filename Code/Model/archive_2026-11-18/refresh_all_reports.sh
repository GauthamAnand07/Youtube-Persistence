#!/usr/bin/env bash
set -euo pipefail
source /home/ganand/miniconda3/etc/profile.d/conda.sh
conda activate yp
python "/home/ganand/Documents/Youtube-Persistence/Code/Data Analysis/Transcript Analysis/analyze_all_creators_start_stop.py"
python "/home/ganand/Documents/Youtube-Persistence/Code/Data Analysis/Video Length Correlation/analyze_video_length_vs_posting.py"
python "/home/ganand/Documents/Youtube-Persistence/Code/Data Analysis/OpenFace Feature Variance/analyze_openface_variance.py"
echo REPORT_REFRESH_COMPLETE
