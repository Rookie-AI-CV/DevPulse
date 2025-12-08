"""系统资源监控模块"""
import time
import psutil
import pynvml
from flask_socketio import SocketIO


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


def get_recent_history(hours=1):
    """获取最近指定小时的历史数据"""
    current_time = time.time() * 1000
    time_ago = current_time - (hours * 3600000)  # 转换为毫秒
    
    recent_indices = [i for i, ts in enumerate(monitoring_data['timestamps']) if ts >= time_ago]
    
    if recent_indices:
        return {
            'cpu': [monitoring_data['cpu'][i] for i in recent_indices],
            'memory': [monitoring_data['memory'][i] for i in recent_indices],
            'gpu': [monitoring_data['gpu'][i] for i in recent_indices],
            'gpu_memory': [monitoring_data['gpu_memory'][i] for i in recent_indices],
            'timestamps': [monitoring_data['timestamps'][i] for i in recent_indices]
        }
    else:
        # 如果没有足够的数据，返回所有数据
        return {
            'cpu': monitoring_data['cpu'],
            'memory': monitoring_data['memory'],
            'gpu': monitoring_data['gpu'],
            'gpu_memory': monitoring_data['gpu_memory'],
            'timestamps': monitoring_data['timestamps']
        }


def monitoring_thread(socketio: SocketIO):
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
        
        # 计算最近1小时的数据
        recent_history = get_recent_history(1)
        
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
            'history_1h': recent_history
        })
        
        time.sleep(1)  # 每秒更新一次

