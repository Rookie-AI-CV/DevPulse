"""使用matplotlib生成图表的工具模块"""
import io
import base64
import matplotlib
matplotlib.use('Agg')  # 使用非交互式后端
import matplotlib.pyplot as plt
import numpy as np
from monitors.csv_monitor import csv_data
from utils.config import BATCH_SIZE_VALUE


def generate_csv_chart(column_name, x_min=None, x_max=None):
    """为指定列生成matplotlib图表，返回base64编码的图片"""
    if column_name not in csv_data.get('data', {}):
        return None
    
    data = csv_data['data'][column_name]
    x_values = csv_data.get('x_axis_values', [])
    
    if not data or not x_values or len(data) != len(x_values):
        return None
    
    # 过滤有效数据
    valid_indices = []
    valid_x = []
    valid_y = []
    
    for i, (x, y) in enumerate(zip(x_values, data)):
        if y is not None and not (isinstance(y, float) and np.isnan(y)):
            # 应用X轴范围过滤
            if x_min is not None and x < x_min:
                continue
            if x_max is not None and x > x_max:
                continue
            valid_indices.append(i)
            valid_x.append(x)
            valid_y.append(y)
    
    if not valid_x or not valid_y:
        return None
    
    # 创建图表
    plt.figure(figsize=(12, 6))
    plt.plot(valid_x, valid_y, linewidth=2, marker='o', markersize=4, label=column_name)
    plt.xlabel(f'BATCH_SIZE * 行号 (BATCH_SIZE={BATCH_SIZE_VALUE})', fontsize=12, fontweight='bold')
    plt.ylabel(column_name, fontsize=12, fontweight='bold')
    plt.title(column_name, fontsize=14, fontweight='bold')
    plt.grid(True, alpha=0.3)
    plt.legend()
    
    # 自动调整Y轴范围
    if valid_y:
        y_min = min(valid_y)
        y_max = max(valid_y)
        y_range = y_max - y_min
        if y_range > 0:
            plt.ylim(y_min - y_range * 0.1, y_max + y_range * 0.1)
        else:
            plt.ylim(y_min * 0.9, y_max * 1.1)
    
    # 如果设置了X轴范围，应用它
    if x_min is not None or x_max is not None:
        current_xlim = plt.xlim()
        if x_min is not None:
            plt.xlim(left=x_min)
        if x_max is not None:
            plt.xlim(right=x_max)
    
    # 保存到内存
    img_buffer = io.BytesIO()
    plt.savefig(img_buffer, format='png', dpi=100, bbox_inches='tight')
    img_buffer.seek(0)
    plt.close()
    
    # 转换为base64
    img_base64 = base64.b64encode(img_buffer.getvalue()).decode('utf-8')
    img_buffer.close()
    
    return img_base64


def generate_all_csv_charts(x_min=None, x_max=None):
    """为所有列生成图表，返回字典 {column_name: base64_image}"""
    charts = {}
    columns = csv_data.get('columns', [])
    
    for col in columns:
        chart_img = generate_csv_chart(col, x_min, x_max)
        if chart_img:
            charts[col] = chart_img
    
    return charts

