# 停止所有「KARDS 卡组图片生成器」的 app.py 服务进程（防止端口被多个实例抢占）
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*kards-deck-image\app.py*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
