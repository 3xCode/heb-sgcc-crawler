"""
多源招投标爬虫 - 站点模块初始化
"""
from .base import BaseCrawler, CrawlResult
from .sgcc_site import SGCCSiteCrawler
from .ccgp_site import CCGPSiteCrawler
from .cmcc_site import CMCCSiteCrawler
from .ctcc_site import CTCCSiteCrawler
from .cucc_site import CUCCSiteCrawler

# 所有支持的站点
ALL_SITES = {
    "sgcc": {
        "name": "国家电网电工交易专区",
        "crawler": SGCCSiteCrawler,
        "url": "https://sgccetp.com.cn/portal/",
        "enabled": True,
        "type": "央企",
    },
    "ccgp": {
        "name": "中国政府采购网",
        "crawler": CCGPSiteCrawler,
        "url": "http://www.ccgp.gov.cn/",
        "enabled": True,
        "type": "政府",
    },
    "cmcc": {
        "name": "中国移动采购与招标网",
        "crawler": CMCCSiteCrawler,
        "url": "https://b2b.10086.cn/",
        "enabled": True,
        "type": "运营商",
    },
    "ctcc": {
        "name": "中国电信阳光采购网",
        "crawler": CTCCSiteCrawler,
        "url": "https://caigou.chinatelecom.com.cn/",
        "enabled": True,
        "type": "运营商",
    },
    "cucc": {
        "name": "中国联通采购与招标网",
        "crawler": CUCCSiteCrawler,
        "url": "https://www.chinaunicombidding.cn/",
        "enabled": True,
        "type": "运营商",
    },
}

def get_enabled_sites():
    """获取所有启用的站点"""
    return {k: v for k, v in ALL_SITES.items() if v["enabled"]}

def get_site_config(site_key):
    """获取单个站点配置"""
    return ALL_SITES.get(site_key)
