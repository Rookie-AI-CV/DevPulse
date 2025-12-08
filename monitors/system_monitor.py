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
    # 获取CUDA版本
    try:
        cuda_version = pynvml.nvmlSystemGetCudaDriverVersion()
        # CUDA版本格式：major * 1000 + minor * 100，例如 12000 = 12.0
        cuda_major = cuda_version // 1000
        cuda_minor = (cuda_version % 1000) // 100
        cuda_version_str = f"{cuda_major}.{cuda_minor}"
    except:
        cuda_version_str = "未知"
except:
    gpu_available = False
    gpu_count = 0
    cuda_version_str = "未知"

# 存储历史数据（保存至少1小时的数据，每秒1个点 = 3600个点）
monitoring_data = {
    'cpu': [],
    'memory': [],
    'gpu': [],  # 平均GPU使用率（保留兼容性）
    'gpu_memory': [],  # 平均GPU显存使用率（保留兼容性）
    'gpus': {},  # 每个GPU的数据 {0: {'gpu': [], 'gpu_memory': []}, 1: {...}}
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
    
    # CUDA版本信息
    stats['cuda_version'] = cuda_version_str
    
    # GPU 使用情况 - 支持多GPU，收集每个GPU的独立数据
    stats['gpus'] = {}
    if gpu_available and gpu_count > 0:
        try:
            # 获取所有GPU的使用率
            gpu_utils = []
            gpu_memories = []
            total_memory = 0
            used_memory = 0
            
            for i in range(gpu_count):
                handle = pynvml.nvmlDeviceGetHandleByIndex(i)
                gpu_util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                gpu_util_value = gpu_util.gpu
                gpu_utils.append(gpu_util_value)
                
                mem_info = pynvml.nvmlDeviceGetMemoryInfo(handle)
                gpu_mem = (mem_info.used / mem_info.total) * 100
                gpu_memories.append(gpu_mem)
                total_memory += mem_info.total
                used_memory += mem_info.used
                
                # 获取GPU名称
                try:
                    gpu_name_bytes = pynvml.nvmlDeviceGetName(handle)
                    if isinstance(gpu_name_bytes, bytes):
                        gpu_name = gpu_name_bytes.decode('utf-8')
                    else:
                        gpu_name = str(gpu_name_bytes)
                except:
                    gpu_name = f'GPU {i}'
                
                # 存储每个GPU的独立数据
                stats['gpus'][i] = {
                    'gpu': gpu_util_value,
                    'gpu_memory': gpu_mem,
                    'gpu_memory_total': mem_info.total / (1024**3),  # GB
                    'gpu_memory_used': mem_info.used / (1024**3),  # GB
                    'gpu_name': gpu_name
                }
            
            # 使用平均值（保留兼容性）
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
    
    result = {
        'cpu': [],
        'memory': [],
        'gpu': [],
        'gpu_memory': [],
        'gpus': {},
        'timestamps': []
    }
    
    if recent_indices:
        result['cpu'] = [monitoring_data['cpu'][i] for i in recent_indices]
        result['memory'] = [monitoring_data['memory'][i] for i in recent_indices]
        result['gpu'] = [monitoring_data['gpu'][i] for i in recent_indices]
        result['gpu_memory'] = [monitoring_data['gpu_memory'][i] for i in recent_indices]
        result['timestamps'] = [monitoring_data['timestamps'][i] for i in recent_indices]
        
        # 处理每个GPU的历史数据
        for gpu_id in monitoring_data['gpus']:
            if gpu_id in monitoring_data['gpus']:
                result['gpus'][gpu_id] = {
                    'gpu': [monitoring_data['gpus'][gpu_id]['gpu'][i] for i in recent_indices if i < len(monitoring_data['gpus'][gpu_id]['gpu'])],
                    'gpu_memory': [monitoring_data['gpus'][gpu_id]['gpu_memory'][i] for i in recent_indices if i < len(monitoring_data['gpus'][gpu_id]['gpu_memory'])]
                }
    else:
        # 如果没有足够的数据，返回所有数据
        result['cpu'] = monitoring_data['cpu']
        result['memory'] = monitoring_data['memory']
        result['gpu'] = monitoring_data['gpu']
        result['gpu_memory'] = monitoring_data['gpu_memory']
        result['timestamps'] = monitoring_data['timestamps']
        result['gpus'] = monitoring_data['gpus']
    
    return result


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
        
        # 更新每个GPU的历史数据（确保gpu_id是字符串，以便JSON序列化）
        for gpu_id, gpu_data in stats.get('gpus', {}).items():
            gpu_id_str = str(gpu_id)  # 转换为字符串，确保JSON序列化一致
            if gpu_id_str not in monitoring_data['gpus']:
                monitoring_data['gpus'][gpu_id_str] = {'gpu': [], 'gpu_memory': []}
            monitoring_data['gpus'][gpu_id_str]['gpu'].append(gpu_data['gpu'])
            monitoring_data['gpus'][gpu_id_str]['gpu_memory'].append(gpu_data['gpu_memory'])
        
        # 限制历史数据长度（保留最近3600个点，约1小时）
        max_points = 3600
        for key in ['cpu', 'memory', 'gpu', 'gpu_memory', 'timestamps']:
            if len(monitoring_data[key]) > max_points:
                monitoring_data[key] = monitoring_data[key][-max_points:]
        
        # 限制每个GPU的历史数据长度（确保gpu_id是字符串）
        for gpu_id in list(monitoring_data['gpus'].keys()):
            gpu_id_str = str(gpu_id)  # 确保是字符串
            if gpu_id_str in monitoring_data['gpus']:
                for key in ['gpu', 'gpu_memory']:
                    if len(monitoring_data['gpus'][gpu_id_str][key]) > max_points:
                        monitoring_data['gpus'][gpu_id_str][key] = monitoring_data['gpus'][gpu_id_str][key][-max_points:]
        
        # 计算最近1小时的数据
        recent_history = get_recent_history(1)
        
        # 准备全部历史数据（包含每个GPU）
        history_all = {
            'cpu': monitoring_data['cpu'],
            'memory': monitoring_data['memory'],
            'gpu': monitoring_data['gpu'],
            'gpu_memory': monitoring_data['gpu_memory'],
            'gpus': monitoring_data['gpus'],
            'timestamps': monitoring_data['timestamps']
        }
        
        # 通过 WebSocket 发送数据（包含全部数据和最近1小时数据）
        socketio.emit('system_stats', {
            'stats': stats,
            'history_all': history_all,
            'history_1h': recent_history
        })
        
        time.sleep(1)  # 每秒更新一次

