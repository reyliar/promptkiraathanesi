$botFile = "bot.py"
$restartDelay = 5
$logFile = "bot_log.txt"

function Write-Log {
    param([string]$message)
    $time = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    "$time - $message" | Tee-Object -FilePath $logFile -Append
}

Write-Log "==============================="
Write-Log "Script basladi"

try {
    while ($true) {

        Write-Log "Bot baslatiliyor..."
        python $botFile 2>&1 | Tee-Object -FilePath $logFile -Append

        $exitCode = $LASTEXITCODE
        Write-Log "Bot kapandi. Exit code: $exitCode"

        if ($exitCode -eq 0) {
            Write-Log "Bot normal kapandi."
            break
        }

        Write-Log "Crash algilandi. $restartDelay saniye sonra restart."
        Start-Sleep -Seconds $restartDelay
    }
}
catch {
    Write-Log "Beklenmeyen hata: $_"
}
finally {
    Write-Log "Script sonlandi."
}

Write-Host ""
Write-Host "Script bitti. Enter'a basinca cikacak..."
Read-Host
