#!/bin/bash

# DevPulse 启动脚本

echo "启动 DevPulse 系统监控工具..."

# 检查 Python 环境
if ! command -v python3 &> /dev/null; then
    echo "错误: 未找到 Python3，请先安装 Python3"
    exit 1
fi

# 检查是否安装了依赖
if [ ! -d "venv" ]; then
    echo "创建虚拟环境..."
    python3 -m venv venv
fi

echo "激活虚拟环境..."
source venv/bin/activate

echo "安装依赖..."
pip install -r requirements.txt

# 检查 LOG_PATH 环境变量
if [ -z "$LOG_PATH" ]; then
    echo "提示: 未设置 LOG_PATH 环境变量，日志监控功能将不可用"
    echo "如需启用日志监控，请运行: export LOG_PATH=/path/to/your/logfile.log"
else
    echo "日志路径: $LOG_PATH"
fi

# 检查 CSV_PATH 环境变量
if [ -z "$CSV_PATH" ]; then
    echo "提示: 未设置 CSV_PATH 环境变量, CSV监控功能将不可用"
    echo "如需启用CSV监控，请运行: export CSV_PATH=/path/to/your/data.csv"
else
    echo "CSV路径: $CSV_PATH"
fi

echo ""
echo "启动 Flask 应用..."
echo "访问地址: http://localhost:6008"
echo "按 Ctrl+C 停止服务"
echo ""

python app.py

