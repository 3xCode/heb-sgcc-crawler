"""
平台模块初始化
"""
from .registry import PLATFORMS, get_enabled, get_by_key, get_stats
from .engine import CrawlerEngine, BidItem
