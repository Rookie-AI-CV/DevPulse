"""CSV 文件监控模块"""
import os
import time
import csv
import math
from flask_socketio import SocketIO
from utils.config import CSV_PATH, BATCH_SIZE_VALUE, X_AXIS_NAME


# CSV 数据存储
csv_data = {
    'columns': [],  # 列名列表
    'data': {},     # 每列的数据 {column_name: [values]}
    'x_axis_values': []  # X轴值（使用BATCH_SIZE）
}

# 用于检测CSV内容是否变化
_last_csv_hash = None
_last_row_count = 0


def csv_monitoring_thread(socketio: SocketIO, stop_event=None):
    """CSV 监控线程，定期全量读取 CSV 文件并绘制曲线"""
    from utils.config import CSV_PATH, reload_config
    
    # 定期全量读取CSV文件
    global _last_csv_hash, _last_row_count
    
    while True:
        # 检查停止标志
        if stop_event and stop_event.is_set():
            break
        
        # 动态重新加载配置
        reload_config()
        from utils.config import CSV_PATH
        
        if not CSV_PATH or not os.path.exists(CSV_PATH):
            # 检查停止标志
            if stop_event and stop_event.is_set():
                break
            time.sleep(5)
            continue
        try:
            # 读取文件内容用于检测变化
            with open(CSV_PATH, 'r', encoding='utf-8', errors='ignore') as f:
                file_content = f.read()
            
            # 计算文件内容的哈希值（简单方法：使用行数和最后几行）
            lines = file_content.strip().split('\n')
            current_row_count = len([line for line in lines if line.strip()]) - 1  # 减去表头
            
            # 生成简单的哈希（使用行数和最后几行内容）
            if len(lines) > 1:
                hash_content = f"{current_row_count}_{lines[-1] if len(lines) > 1 else ''}"
                current_hash = hash(hash_content)
            else:
                current_hash = None
                current_row_count = 0
            
            # 检查内容是否变化
            if current_hash == _last_csv_hash and current_row_count == _last_row_count:
                # 内容没有变化，跳过发送
                if stop_event and stop_event.is_set():
                    break
                time.sleep(5)
                continue
            
            # 内容有变化，更新哈希和行数
            _last_csv_hash = current_hash
            _last_row_count = current_row_count
            
            # 清空之前的数据
            csv_data['columns'] = []
            csv_data['data'] = {}
            csv_data['x_axis_values'] = []
            
            with open(CSV_PATH, 'r', encoding='utf-8', errors='ignore') as f:
                reader = csv.DictReader(f)
                if not reader.fieldnames:
                    if stop_event and stop_event.is_set():
                        break
                    time.sleep(5)  # 如果文件为空，等待5秒后重试
                    continue
                
                # 初始化列名（排除可能的索引列）
                all_columns = [col for col in reader.fieldnames if col.strip()]
                csv_data['columns'] = all_columns
                
                # 初始化数据存储
                for col in csv_data['columns']:
                    csv_data['data'][col] = []
                
                # 读取所有数据行
                rows = list(reader)
                
                if len(rows) == 0:
                    # 如果没有数据，发送空数据
                    socketio.emit('csv_data', {
                        'columns': csv_data['columns'],
                        'data': {},
                        'x_axis_values': [],
                        'batch_size': BATCH_SIZE_VALUE,
                        'csv_path': CSV_PATH
                    })
                    if stop_event and stop_event.is_set():
                        break
                    time.sleep(5)  # 等待5秒后重试
                    continue
                else:
                    # 解析所有数据行
                    row_index = 0
                    for row in rows:
                        # 跳过空行
                        if not any(row.values()):
                            continue
                        
                        # X轴从0开始，都是整数：0, 1, 2, 3, ...
                        csv_data['x_axis_values'].append(row_index)
                        
                        # 读取每一列的数据
                        for col in csv_data['columns']:
                            try:
                                # 安全获取单元格值，处理None和空值
                                raw_value = row.get(col, '') if col in row else ''
                                if raw_value is None:
                                    cell_value = ''
                                else:
                                    cell_value = str(raw_value).strip()
                                
                                if cell_value:
                                    # 确保转换为数字（float），而不是字符串
                                    value = float(cell_value)
                                else:
                                    # 空值使用 NaN
                                    value = float('nan')
                            except (ValueError, TypeError, AttributeError) as e:
                                # 如果无法转换为数字，使用 NaN
                                value = float('nan')
                            
                            # 确保每个列都有数据数组
                            if col not in csv_data['data']:
                                csv_data['data'][col] = []
                            csv_data['data'][col].append(value)
                        
                        row_index += 1
                    
                    # 将NaN转换为null以便JSON序列化，确保所有数据都是数字格式
                    cleaned_data = {}
                    for col in csv_data['columns']:
                        if col in csv_data['data']:
                            cleaned_data[col] = [
                                None if (isinstance(v, float) and math.isnan(v)) else float(v) if v is not None else None
                                for v in csv_data['data'][col]
                            ]
                    
                    # 确保X轴值都是整数
                    x_axis_int = [int(x) for x in csv_data['x_axis_values']]
                    
                    # 只在内容变化时发送数据
                    socketio.emit('csv_data', {
                        'columns': csv_data['columns'],
                        'data': cleaned_data,
                        'x_axis_values': x_axis_int,  # 确保是整数列表
                        'batch_size': float(BATCH_SIZE_VALUE),  # 确保是数字
                        'x_axis_name': X_AXIS_NAME,  # X轴名称
                        'csv_path': CSV_PATH
                    })
                    
        except Exception as e:
            socketio.emit('csv_error', {'error': f'CSV 读取失败: {str(e)}'})
            # 错误日志保留，但减少输出频率
        
        # 检查停止标志（在sleep前）
        if stop_event and stop_event.is_set():
            break
        
        # 定期刷新（每5秒读取一次）
        time.sleep(5)


def get_csv_data():
    """获取 CSV 数据"""
    if not CSV_PATH or not os.path.exists(CSV_PATH):
        return {'error': 'CSV 文件不存在', 'csv_path': CSV_PATH}
    
    try:
        # 将NaN转换为null以便JSON序列化，确保所有数据都是数字格式
        cleaned_data = {}
        for col in csv_data.get('columns', []):
            if col in csv_data.get('data', {}):
                cleaned_data[col] = [
                    None if (isinstance(v, float) and math.isnan(v)) else float(v) if v is not None else None
                    for v in csv_data['data'][col]
                ]
        
        # 确保X轴值都是整数
        x_axis_int = [int(x) for x in csv_data.get('x_axis_values', [])]
        
        return {
            'columns': csv_data.get('columns', []),
            'data': cleaned_data,
            'x_axis_values': x_axis_int,  # 确保是整数列表
            'batch_size': float(BATCH_SIZE_VALUE),  # 确保是数字
            'x_axis_name': X_AXIS_NAME,  # X轴名称
            'csv_path': CSV_PATH
        }
    except Exception as e:
        return {'error': str(e), 'csv_path': CSV_PATH}

