import os
import time
import psutil
import threading
import csv
import math
from flask import Flask, render_template, jsonify
from flask_socketio import SocketIO, emit
import pynvml  # NVIDIA GPU 监控

app = Flask(__name__)
app.config['SECRET_KEY'] = 'devpulse-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*")

# 初始化 NVIDIA GPU 监控
try:
    pynvml.nvmlInit()
    gpu_available = True
    gpu_count = pynvml.nvmlDeviceGetCount()
except:
    gpu_available = False
    gpu_count = 0

# 存储历史数据（保存至少1小时的数据，每秒1个点 = 3600个点）
monitoring_data = {
    'cpu': [],
    'memory': [],
    'gpu': [],
    'gpu_memory': [],
    'timestamps': []
}

# 日志文件路径
LOG_PATH = os.getenv('LOG_PATH', '')

# CSV 文件路径
CSV_PATH = os.getenv('CSV_PATH', '')

# BATCH_SIZE 环境变量（用于X轴）
BATCH_SIZE = os.getenv('BATCH_SIZE', '1')
try:
    BATCH_SIZE_VALUE = float(BATCH_SIZE)
except (ValueError, TypeError):
    BATCH_SIZE_VALUE = 1.0

# CSV 数据存储
csv_data = {
    'columns': [],  # 列名列表
    'data': {},     # 每列的数据 {column_name: [values]}
    'x_axis_values': []  # X轴值（使用BATCH_SIZE）
}

def get_system_stats():
    """获取系统资源使用情况"""
    stats = {}
    
    # CPU 使用率 - 显示所有核心的总和
    cpu_percents = psutil.cpu_percent(percpu=True, interval=0.1)
    stats['cpu'] = sum(cpu_percents)  # 所有核心的总和，16核满负荷就是1600%
    stats['cpu_cores'] = len(cpu_percents)  # CPU核心数
    
    # 内存使用情况
    memory = psutil.virtual_memory()
    stats['memory'] = memory.percent
    stats['memory_total'] = memory.total / (1024**3)  # GB
    stats['memory_used'] = memory.used / (1024**3)  # GB
    
    # GPU 使用情况 - 支持多GPU，取平均值或第一个GPU
    if gpu_available and gpu_count > 0:
        try:
            # 获取所有GPU的平均使用率
            gpu_utils = []
            gpu_memories = []
            total_memory = 0
            used_memory = 0
            
            for i in range(gpu_count):
                handle = pynvml.nvmlDeviceGetHandleByIndex(i)
                gpu_util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                gpu_utils.append(gpu_util.gpu)
                
                mem_info = pynvml.nvmlDeviceGetMemoryInfo(handle)
                gpu_mem = (mem_info.used / mem_info.total) * 100
                gpu_memories.append(gpu_mem)
                total_memory += mem_info.total
                used_memory += mem_info.used
            
            # 使用平均值
            stats['gpu'] = sum(gpu_utils) / len(gpu_utils) if gpu_utils else 0
            stats['gpu_memory'] = sum(gpu_memories) / len(gpu_memories) if gpu_memories else 0
            stats['gpu_memory_total'] = total_memory / (1024**3)  # GB
            stats['gpu_memory_used'] = used_memory / (1024**3)  # GB
            stats['gpu_count'] = gpu_count
        except Exception as e:
            stats['gpu'] = 0
            stats['gpu_memory'] = 0
            stats['gpu_memory_total'] = 0
            stats['gpu_memory_used'] = 0
            stats['gpu_count'] = 0
    else:
        stats['gpu'] = 0
        stats['gpu_memory'] = 0
        stats['gpu_memory_total'] = 0
        stats['gpu_memory_used'] = 0
        stats['gpu_count'] = 0
    
    return stats

def monitoring_thread():
    """监控线程，定期发送系统资源数据"""
    while True:
        stats = get_system_stats()
        timestamp = time.time() * 1000  # 毫秒时间戳
        
        # 更新历史数据（保留至少1小时的数据，3600个点）
        monitoring_data['cpu'].append(stats['cpu'])
        monitoring_data['memory'].append(stats['memory'])
        monitoring_data['gpu'].append(stats['gpu'])
        monitoring_data['gpu_memory'].append(stats['gpu_memory'])
        monitoring_data['timestamps'].append(timestamp)
        
        # 限制历史数据长度（保留最近3600个点，约1小时）
        max_points = 3600
        for key in monitoring_data:
            if len(monitoring_data[key]) > max_points:
                monitoring_data[key] = monitoring_data[key][-max_points:]
        
        # 计算最近1小时的数据（3600秒 = 3600个点）
        current_time = timestamp
        one_hour_ago = current_time - 3600000  # 1小时前的时间戳（毫秒）
        
        # 筛选最近1小时的数据
        recent_indices = [i for i, ts in enumerate(monitoring_data['timestamps']) if ts >= one_hour_ago]
        
        if recent_indices:
            recent_cpu = [monitoring_data['cpu'][i] for i in recent_indices]
            recent_memory = [monitoring_data['memory'][i] for i in recent_indices]
            recent_gpu = [monitoring_data['gpu'][i] for i in recent_indices]
            recent_gpu_memory = [monitoring_data['gpu_memory'][i] for i in recent_indices]
            recent_timestamps = [monitoring_data['timestamps'][i] for i in recent_indices]
        else:
            # 如果没有1小时的数据，返回所有数据
            recent_cpu = monitoring_data['cpu']
            recent_memory = monitoring_data['memory']
            recent_gpu = monitoring_data['gpu']
            recent_gpu_memory = monitoring_data['gpu_memory']
            recent_timestamps = monitoring_data['timestamps']
        
        # 通过 WebSocket 发送数据（包含全部数据和最近1小时数据）
        socketio.emit('system_stats', {
            'stats': stats,
            'history_all': {
                'cpu': monitoring_data['cpu'],
                'memory': monitoring_data['memory'],
                'gpu': monitoring_data['gpu'],
                'gpu_memory': monitoring_data['gpu_memory'],
                'timestamps': monitoring_data['timestamps']
            },
            'history_1h': {
                'cpu': recent_cpu,
                'memory': recent_memory,
                'gpu': recent_gpu,
                'gpu_memory': recent_gpu_memory,
                'timestamps': recent_timestamps
            }
        })
        
        time.sleep(1)  # 每秒更新一次

def log_monitoring_thread():
    """日志监控线程，定期读取日志文件"""
    if not LOG_PATH or not os.path.exists(LOG_PATH):
        return
    
    last_position = 0
    while True:
        try:
            with open(LOG_PATH, 'r', encoding='utf-8', errors='ignore') as f:
                f.seek(last_position)
                new_lines = f.readlines()
                last_position = f.tell()
                
                if new_lines:
                    # 发送新的日志行
                    for line in new_lines:
                        socketio.emit('log_line', {'line': line.rstrip()})
        except Exception as e:
            socketio.emit('log_error', {'error': str(e)})
        
        time.sleep(0.5)  # 每0.5秒检查一次

def csv_monitoring_thread():
    """CSV 监控线程，定期全量读取 CSV 文件并绘制曲线"""
    if not CSV_PATH or not os.path.exists(CSV_PATH):
        return
    
    # 定期全量读取CSV文件
    while True:
        try:
            # 清空之前的数据
            csv_data['columns'] = []
            csv_data['data'] = {}
            csv_data['x_axis_values'] = []
            
            with open(CSV_PATH, 'r', encoding='utf-8', errors='ignore') as f:
                reader = csv.DictReader(f)
                if not reader.fieldnames:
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
                    time.sleep(5)  # 等待5秒后重试
                    continue
                else:
                    # 解析所有数据行
                    row_index = 0
                    for row in rows:
                        # 跳过空行
                        if not any(row.values()):
                            continue
                        
                        # X轴值：使用 BATCH_SIZE * (行号 + 1)
                        # 这样第一行是 BATCH_SIZE，第二行是 2*BATCH_SIZE，以此类推
                        x_value = BATCH_SIZE_VALUE * (row_index + 1)
                        csv_data['x_axis_values'].append(x_value)
                        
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
                    
                    # 发送全部数据
                    print(f"发送CSV数据: 列数={len(csv_data['columns'])}, 数据点={len(csv_data['x_axis_values'])}, BATCH_SIZE={BATCH_SIZE_VALUE}")
                    if csv_data['data']:
                        for col in csv_data['columns']:
                            if col in csv_data['data']:
                                data_len = len(csv_data['data'][col])
                                print(f"  列 {col}: {data_len} 个数据点")
                    
                    # 将NaN转换为null以便JSON序列化
                    cleaned_data = {}
                    for col in csv_data['columns']:
                        if col in csv_data['data']:
                            cleaned_data[col] = [
                                None if (isinstance(v, float) and math.isnan(v)) else v 
                                for v in csv_data['data'][col]
                            ]
                    
                    socketio.emit('csv_data', {
                        'columns': csv_data['columns'],
                        'data': cleaned_data,
                        'x_axis_values': csv_data['x_axis_values'],
                        'batch_size': BATCH_SIZE_VALUE,
                        'csv_path': CSV_PATH
                    })
                    
        except Exception as e:
            socketio.emit('csv_error', {'error': f'CSV 读取失败: {str(e)}'})
            print(f"CSV 读取错误: {str(e)}")
        
        # 定期刷新（每5秒读取一次）
        time.sleep(5)

@app.route('/')
def index():
    """主页面"""
    return render_template('index.html')

@app.route('/api/stats')
def get_stats():
    """获取当前系统资源状态"""
    return jsonify(get_system_stats())

@app.route('/api/logs')
def get_logs():
    """获取日志文件内容（如果存在）"""
    if not LOG_PATH or not os.path.exists(LOG_PATH):
        return jsonify({'error': '日志文件不存在', 'log_path': LOG_PATH})
    
    try:
        with open(LOG_PATH, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
            return jsonify({
                'logs': [line.rstrip() for line in lines[-100:]],  # 最近100行
                'log_path': LOG_PATH
            })
    except Exception as e:
        return jsonify({'error': str(e), 'log_path': LOG_PATH})

@app.route('/api/csv')
def get_csv():
    """获取 CSV 文件信息（如果存在）"""
    if not CSV_PATH or not os.path.exists(CSV_PATH):
        return jsonify({'error': 'CSV 文件不存在', 'csv_path': CSV_PATH})
    
    try:
        # 将NaN转换为null以便JSON序列化
        cleaned_data = {}
        for col in csv_data.get('columns', []):
            if col in csv_data.get('data', {}):
                cleaned_data[col] = [
                    None if (isinstance(v, float) and math.isnan(v)) else v 
                    for v in csv_data['data'][col]
                ]
        
        return jsonify({
            'columns': csv_data.get('columns', []),
            'data': cleaned_data,
            'x_axis_values': csv_data.get('x_axis_values', []),
            'batch_size': BATCH_SIZE_VALUE,
            'csv_path': CSV_PATH
        })
    except Exception as e:
        return jsonify({'error': str(e), 'csv_path': CSV_PATH})

@socketio.on('connect')
def handle_connect():
    """客户端连接时"""
    emit('connected', {'status': '已连接'})
    # 发送当前状态
    stats = get_system_stats()
    
    # 计算最近1小时的数据
    current_time = time.time() * 1000
    one_hour_ago = current_time - 3600000
    recent_indices = [i for i, ts in enumerate(monitoring_data['timestamps']) if ts >= one_hour_ago]
    
    if recent_indices:
        recent_cpu = [monitoring_data['cpu'][i] for i in recent_indices]
        recent_memory = [monitoring_data['memory'][i] for i in recent_indices]
        recent_gpu = [monitoring_data['gpu'][i] for i in recent_indices]
        recent_gpu_memory = [monitoring_data['gpu_memory'][i] for i in recent_indices]
        recent_timestamps = [monitoring_data['timestamps'][i] for i in recent_indices]
    else:
        recent_cpu = monitoring_data['cpu']
        recent_memory = monitoring_data['memory']
        recent_gpu = monitoring_data['gpu']
        recent_gpu_memory = monitoring_data['gpu_memory']
        recent_timestamps = monitoring_data['timestamps']
    
    emit('system_stats', {
        'stats': stats,
        'history_all': {
            'cpu': monitoring_data['cpu'],
            'memory': monitoring_data['memory'],
            'gpu': monitoring_data['gpu'],
            'gpu_memory': monitoring_data['gpu_memory'],
            'timestamps': monitoring_data['timestamps']
        },
        'history_1h': {
            'cpu': recent_cpu,
            'memory': recent_memory,
            'gpu': recent_gpu,
            'gpu_memory': recent_gpu_memory,
            'timestamps': recent_timestamps
        }
    })
    
    # 如果 CSV 数据已加载，发送 CSV 数据
    if CSV_PATH and csv_data.get('columns'):
        # 将NaN转换为null以便JSON序列化
        cleaned_data = {}
        for col in csv_data.get('columns', []):
            if col in csv_data.get('data', {}):
                cleaned_data[col] = [
                    None if (isinstance(v, float) and math.isnan(v)) else v 
                    for v in csv_data['data'][col]
                ]
        
        emit('csv_data', {
            'columns': csv_data['columns'],
            'data': cleaned_data,
            'x_axis_values': csv_data.get('x_axis_values', []),
            'batch_size': BATCH_SIZE_VALUE,
            'csv_path': CSV_PATH
        })

if __name__ == '__main__':
    # 启动监控线程
    monitoring_thread_obj = threading.Thread(target=monitoring_thread, daemon=True)
    monitoring_thread_obj.start()
    
    # 启动日志监控线程
    if LOG_PATH:
        log_thread_obj = threading.Thread(target=log_monitoring_thread, daemon=True)
        log_thread_obj.start()
    
    # 启动 CSV 监控线程
    if CSV_PATH:
        csv_thread_obj = threading.Thread(target=csv_monitoring_thread, daemon=True)
        csv_thread_obj.start()
    
    # 启动 Flask 应用
    socketio.run(app, host='0.0.0.0', port=6008, debug=True)
