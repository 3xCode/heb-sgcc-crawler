#!/bin/bash
# ============================================
# SGCC 招标公告监控系统 - 一键启动脚本
# ============================================
# 用法:
#   bash start.sh              # 启动Web+监控（前台）
#   bash start.sh --daemon      # 后台运行
#   bash start.sh --stop        # 停止所有服务
#   bash start.sh --status      # 查看状态
# ============================================

cd "$(dirname "$0")"
PROJECT_DIR="$(pwd)"
WEB_LOG="/tmp/sgcc_web.log"
MONITOR_LOG="/tmp/sgcc_monitor.log"
PID_DIR="$PROJECT_DIR/data"
mkdir -p "$PID_DIR"

PYTHON="/home/dell/anaconda3/bin/conda run -p /home/dell/anaconda3 --no-capture-output python"

start_web() {
    echo "🌐 启动Web界面..."
    nohup $PYTHON main.py --web --web-port 5000 > "$WEB_LOG" 2>&1 &
    echo $! > "$PID_DIR/web.pid"
    sleep 2
    if curl -s http://localhost:5000/api/stats > /dev/null 2>&1; then
        echo "   ✅ Web界面已启动: http://localhost:5000"
    else
        echo "   ⚠️  Web启动可能失败，查看日志: tail -f $WEB_LOG"
    fi
}

start_monitor() {
    echo "🤖 启动自动监控（每30分钟检查）..."
    nohup $PYTHON monitor.py --interval 30 --pages 15 > "$MONITOR_LOG" 2>&1 &
    echo $! > "$PID_DIR/monitor.pid"
    sleep 2
    if ps -p $(cat "$PID_DIR/monitor.pid") > /dev/null 2>&1; then
        echo "   ✅ 监控已启动，日志: tail -f $MONITOR_LOG"
    else
        echo "   ⚠️  监控启动可能失败"
    fi
}

stop_service() {
    local name=$1
    local pidfile="$PID_DIR/$name.pid"
    if [ -f "$pidfile" ]; then
        local pid=$(cat "$pidfile")
        if ps -p $pid > /dev/null 2>&1; then
            kill $pid 2>/dev/null
            echo "   已停止 $name (PID: $pid)"
        fi
        rm -f "$pidfile"
    fi
    pkill -f "python main.py --web" 2>/dev/null
    pkill -f "python monitor.py" 2>/dev/null
}

case "${1:-start}" in
    --stop)
        echo "🛑 停止所有服务..."
        stop_service "web"
        stop_service "monitor"
        echo "   完成"
        ;;
    --status)
        echo "📊 服务状态:"
        if ps aux | grep -v grep | grep "main.py --web" > /dev/null; then
            echo "   🌐 Web界面: ✅ 运行中 (http://localhost:5000)"
        else
            echo "   🌐 Web界面: ❌ 未运行"
        fi
        if ps aux | grep -v grep | grep "monitor.py" > /dev/null; then
            echo "   🤖 自动监控: ✅ 运行中"
        else
            echo "   🤖 自动监控: ❌ 未运行"
        fi
        curl -s http://localhost:5000/api/stats 2>/dev/null | python3 -m json.tool 2>/dev/null
        ;;
    --daemon)
        start_web
        start_monitor
        echo ""
        echo "✅ 所有服务已在后台启动！"
        echo "   Web界面: http://localhost:5000"
        echo "   监控日志: tail -f $MONITOR_LOG"
        echo "   停止服务: bash start.sh --stop"
        echo "   查看状态: bash start.sh --status"
        ;;
    *)
        echo "🚀 启动SGCC招标监控系统..."
        start_web
        echo ""
        echo "💡 提示:"
        echo "   Web界面: http://localhost:5000"
        echo "   运行一次监控: python monitor.py --once --pages 15"
        echo "   后台持续监控: bash start.sh --daemon"
        echo "   分析已有数据: python main.py --analyze-all"
        ;;
esac
