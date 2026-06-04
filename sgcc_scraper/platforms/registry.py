"""
平台注册表 — 所有招投标平台的统一配置

每个平台一条记录，解耦于爬虫逻辑。
新增平台只需在此添加配置即可。
"""
import os

# ============================================================
# 平台策略类型说明:
#   spa_playwright  - SPA单页应用，需Playwright浏览器
#   html_requests   - 传统HTML页面，requests+BeautifulSoup即可
#   api_json        - 有公开API接口
#   spa_sgcc        - 国网系SPA（含SM加密，特殊处理）
# ============================================================

PLATFORMS = [
    # ==================== 国家电网系 ====================
    {
        "key": "sgcc_etp",
        "name": "国网电子商务平台-电工交易专区",
        "url": "https://sgccetp.com.cn/portal/",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_sgcc",
        "enabled": True,
        "note": "已有完整爬虫",
    },
    {
        "key": "sgcc_ecp2",
        "name": "国网电子商务平台2.0(ECP2.0)",
        "url": "https://ecp.sgcc.com.cn/",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_sgcc",
        "enabled": True,
    },
    {
        "key": "sgcc_bosp",
        "name": "国网BOSP账号系统",
        "url": "https://bosp.sgm.sgcc.com.cn",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },
    {
        "key": "sgcc_js_hyzb",
        "name": "国网江苏电力-地市采购代理平台",
        "url": "https://bid.js.sgcc.com.cn/hyzb/initMain.action?ZZXZ=HYZB",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },
    {
        "key": "sgcc_js_xljt",
        "name": "江苏兴力集体企业招标",
        "url": "https://bid.js.sgcc.com.cn/jtqyzb/initMain.action?ZZXZ=XLZB",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },
    {
        "key": "sgcc_js_xlds",
        "name": "江苏兴力地市企业招标",
        "url": "https://bid.js.sgcc.com.cn/xlzb/initMain.action?ZZXZ=XLZB",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },
    {
        "key": "sgcc_js_tyzb",
        "name": "江苏离线招投标工具",
        "url": "https://bid.js.sgcc.com.cn/tyzb/tyzb2.0/fwdt/index.html#/login?ZZXZ=GWJSZB",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": False,  # 工具类平台，非公告发布
    },
    {
        "key": "sgcc_sd",
        "name": "山东电力招标辅助系统",
        "url": "http://www.sd.sgcc.com.cn/gysfw/ztbgl/#indexview",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },
    {
        "key": "sgcc_zj",
        "name": "浙江省电力公司招标网",
        "url": "http://www.zj.sgcc.com.cn/",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },
    {
        "key": "sgcc_zj_dlzb",
        "name": "浙江省电力采购中心",
        "url": "https://www.zjdlzb.com/login.jsp",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": False,
    },
    {
        "key": "sgcc_zj_wz",
        "name": "国网浙江智慧物资(E链)",
        "url": "https://ess.zj.sgcc.com.cn",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },
    {
        "key": "sgcc_jibei",
        "name": "网冀北招标采购云平台",
        "url": "http://zbcg.jibei.sgcc.com.cn",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },
    {
        "key": "sgcc_znkj",
        "name": "国网智能科技股份有限公司",
        "url": "http://60.208.60.172:19000/login",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },
    {
        "key": "sgcc_xj",
        "name": "国网新疆e物资注册",
        "url": "https://ess.xj.sgcc.com.cn",
        "type": "央企",
        "group": "国家电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },

    # ==================== 南方电网 ====================
    {
        "key": "csg",
        "name": "中国南方电网阳光电子商务",
        "url": "http://www.bidding.csg.cn/",
        "type": "央企",
        "group": "南方电网",
        "strategy": "spa_playwright",
        "enabled": True,
    },

    # ==================== 五大发电集团 ====================
    {
        "key": "huaneng",
        "name": "华能集团电子商务平台",
        "url": "http://ec.chng.com.cn/ecmall/",
        "type": "央企",
        "group": "华能集团",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='announcement'], a[href*='notice'], .announcement-list a, [class*='list'] a[href*='detail']",
    },
    {
        "key": "huadian",
        "name": "华电集团电子商务平台",
        "url": "https://www.chdtp.com/",
        "type": "央企",
        "group": "华电集团",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='announcement'], a[href*='notice'], .el-table a, table a[href*='detail']",
    },
    {
        "key": "guodian",
        "name": "国电集团公司电子商务平台",
        "url": "http://www.cgdc.com.cn/",
        "type": "央企",
        "group": "国电集团",
        "strategy": "spa_playwright",
        "enabled": False,
        "list_item_selector": "a[href*='announcement'], a[href*='notice'], .list a, table a",
    },
    {
        "key": "spic",
        "name": "国家电投电子商务平台",
        "url": "https://ebid.espic.com.cn/",
        "type": "央企",
        "group": "国家电投",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='announcement'], a[href*='bid'], .el-table a, table a[href*='detail']",
    },
    {
        "key": "spic_cpeinet",
        "name": "国家电投电力设备采购网",
        "url": "http://www.cpeinet.com.cn/",
        "type": "央企",
        "group": "国家电投",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },
    {
        "key": "datang",
        "name": "大唐集团电子采购平台",
        "url": "http://www.cdt-ec.com/home/",
        "type": "央企",
        "group": "大唐集团",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], .list a, table a[href*='detail']",
    },
    {
        "key": "chnenergy",
        "name": "国家能源招标网",
        "url": "http://www.chnenergybidding.com.cn/bidweb/",
        "type": "央企",
        "group": "国家能源集团",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },
    {
        "key": "chnenergy_e",
        "name": "国家能源E购平台",
        "url": "https://www.neep.shop/",
        "type": "央企",
        "group": "国家能源集团",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], .list a, table a",
    },

    # ==================== 核电/中核/中广核 ====================
    {
        "key": "cgnpc",
        "name": "中广核电子商务平台",
        "url": "https://ecp.cgnpc.com.cn/",
        "type": "央企",
        "group": "中广核",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], .el-table a, table a",
    },
    {
        "key": "cnnc",
        "name": "中核集团电子采购平台",
        "url": "https://www.cnncecp.com/",
        "type": "央企",
        "group": "中核集团",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], .list a, table a",
    },

    # ==================== 其他央企 ====================
    {
        "key": "crc",
        "name": "华润集团电子商务平台",
        "url": "http://szecp.crc.com.cn/TPBidder/memberLogin?type=1",
        "type": "央企",
        "group": "华润集团",
        "strategy": "spa_playwright",
        "enabled": False,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },
    {
        "key": "crc_power",
        "name": "华润供应商门户(电力)",
        "url": "http://b2b.crpower.com.cn",
        "type": "央企",
        "group": "华润集团",
        "strategy": "spa_playwright",
        "enabled": False,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },
    {
        "key": "ceec",
        "name": "中国能建电子采购平台",
        "url": "http://ec.ceec.net.cn/",
        "type": "央企",
        "group": "中国能建",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], .list a, table a[href*='detail']",
    },
    {
        "key": "cnooc",
        "name": "中海油采办业务系统",
        "url": "https://buy.cnooc.com.cn/cbjylogin/login",
        "type": "央企",
        "group": "中海油",
        "strategy": "spa_playwright",
        "enabled": False,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },
    {
        "key": "ctg",
        "name": "中国三峡集团电子采购平台",
        "url": "http://epp.ctg.com.cn/",
        "type": "央企",
        "group": "三峡集团",
        "strategy": "spa_playwright",
        "enabled": False,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], .list a, table a",
    },
    {
        "key": "sdic",
        "name": "国家开发投资集团电子采购平台",
        "url": "http://eps.sdic.com.cn/",
        "type": "央企",
        "group": "国投集团",
        "strategy": "spa_playwright",
        "enabled": False,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },
    {
        "key": "weain",
        "name": "全军武器装备采购信息网",
        "url": "http://www.weain.mil.cn/",
        "type": "军队",
        "group": "军队采购",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='detail'], .list a, [class*='list'] a",
    },

    # ==================== 地方能源/电力 ====================
    {
        "key": "zhejiang_energy",
        "name": "浙能商务网(浙能集团)",
        "url": "http://www.zeec.cn/",
        "type": "地方国企",
        "group": "浙能集团",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], .list a, table a",
    },
    {
        "key": "zhejiang_energy_srm",
        "name": "浙能集团寻源与供应商管理平台",
        "url": "http://srm.zjenergy.com.cn/irj/portal",
        "type": "地方国企",
        "group": "浙能集团",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },
    {
        "key": "zhejiang_energy_zsrm",
        "name": "浙江省能源集团供应商管理",
        "url": "https://zsrm.zjenergy.com.cn/",
        "type": "地方国企",
        "group": "浙能集团",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },
    {
        "key": "fujian_yili",
        "name": "福建亿力招标平台",
        "url": "http://www.fjylzb.com.cn/ebidding/login",
        "type": "地方国企",
        "group": "福建亿力",
        "strategy": "spa_playwright",
        "enabled": False,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], .list a, table a",
    },
    {
        "key": "beijing_jingneng",
        "name": "北京能源招标网",
        "url": "http://www.be-bidding.com/gjdq/jingneng/index.jsp",
        "type": "地方国企",
        "group": "京能集团",
        "strategy": "html_requests",
        "enabled": True,
        "list_item_selector": "a[href*='.htm'], a[href*='detail'], table a",
    },
    {
        "key": "beijing_jingneng_ec",
        "name": "北京京能电子商务平台",
        "url": "https://www.be-bidding.com",
        "type": "地方国企",
        "group": "京能集团",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },
    {
        "key": "neimenggu_zb",
        "name": "内蒙古招标投标平台",
        "url": "http://impc.e-bidding.org/",
        "type": "地方国企",
        "group": "内蒙古电力",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], .list a, table a",
    },
    {
        "key": "neimenggu_dl",
        "name": "内蒙古电力集团电子商务系统",
        "url": "http://www.mnzb.com.cn",
        "type": "地方国企",
        "group": "内蒙古电力",
        "strategy": "spa_playwright",
        "enabled": False,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },

    # ==================== 第三方招标平台 ====================
    {
        "key": "zzlh",
        "name": "中招联合招标采购平台",
        "url": "https://www.365trade.com.cn",
        "type": "第三方",
        "group": "中招联合",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='trade'], a[href*='bulletin'], .list a, table a",
    },
    {
        "key": "gzzj",
        "name": "广咨国际电子招投标交易平台",
        "url": "https://www.gzebid.cn",
        "type": "第三方",
        "group": "广咨国际",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='bulletin'], .list a, table a",
    },
    {
        "key": "zjycgzx",
        "name": "浙江云采购中心(大有)",
        "url": "https://dayou.zjycgzx.com/tendering_hy/dist/index.html",
        "type": "第三方",
        "group": "浙江云采购",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='tendering'], .el-table a, table a",
    },
    {
        "key": "e_zhaobiao",
        "name": "智能招投标工具(e招投)",
        "url": "https://www.e-zhaobiao.com.cn",
        "type": "第三方",
        "group": "e招投",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='bulletin'], .list a, table a",
    },
    {
        "key": "zmey",
        "name": "中煤易购",
        "url": "https://www.zmly.com",
        "type": "央企",
        "group": "中煤集团",
        "strategy": "spa_playwright",
        "enabled": False,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], table a",
    },
    {
        "key": "hangtian",
        "name": "航天电子采购平台",
        "url": "https://www.ispacechina.com",
        "type": "央企",
        "group": "航天科技",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='announcement'], .list a, table a",
    },

    # ==================== 政府/地方 ====================
    {
        "key": "ccgp",
        "name": "中国政府采购网",
        "url": "http://www.ccgp.gov.cn/",
        "type": "政府",
        "group": "财政部",
        "strategy": "html_requests",
        "enabled": True,
        "note": "已有完整爬虫",
    },
    {
        "key": "ccgp_tianjin",
        "name": "天津市政府采购平台",
        "url": "http://ccgp-tianjin.gov.cn/",
        "type": "政府",
        "group": "地方财政",
        "strategy": "html_requests",
        "enabled": True,
    },

    # ==================== 运营商 ====================
    {
        "key": "cmcc",
        "name": "中国移动采购与招标网",
        "url": "https://b2b.10086.cn/b2b/main/listVendorNotice.html?noticeType=2",
        "type": "运营商",
        "group": "中国移动",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='公告'], .notice-item a, .bid-item a",
        "note": "SPA需登录，公开列表有限",
    },
    {
        "key": "ctcc",
        "name": "中国电信阳光采购网",
        "url": "https://caigou.chinatelecom.com.cn/MSS-PORTAL/announcementjoin/list.do",
        "type": "运营商",
        "group": "中国电信",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='announcement'], a[href*='notice'], table a[href*='detail']",
    },
    {
        "key": "cucc",
        "name": "中国联通采购与招标网",
        "url": "https://www.chinaunicombidding.cn/jsp/cnceb/web/business/ysNotice.jsp",
        "type": "运营商",
        "group": "中国联通",
        "strategy": "spa_playwright",
        "enabled": True,
        "list_item_selector": "a[href*='notice'], a[href*='detail'], table a",
    },
]


# ============================================================
# 辅助函数
# ============================================================

def get_enabled():
    """获取所有启用的平台"""
    return [p for p in PLATFORMS if p["enabled"]]

def get_by_key(key):
    """按key查找平台"""
    for p in PLATFORMS:
        if p["key"] == key:
            return p
    return None

def get_by_group(group):
    """按组查找"""
    return [p for p in PLATFORMS if p["group"] == group]

def get_by_strategy(strategy):
    """按策略类型查找"""
    return [p for p in PLATFORMS if p["strategy"] == strategy]

def get_stats():
    """统计信息"""
    enabled = get_enabled()
    groups = {}
    for p in enabled:
        g = p["group"]
        groups[g] = groups.get(g, 0) + 1
    return {
        "total": len(PLATFORMS),
        "enabled": len(enabled),
        "disabled": len(PLATFORMS) - len(enabled),
        "by_group": groups,
        "by_strategy": {s: len(get_by_strategy(s)) for s in ["spa_playwright", "spa_sgcc", "html_requests"]},
    }

if __name__ == "__main__":
    import json
    print(json.dumps(get_stats(), ensure_ascii=False, indent=2))
