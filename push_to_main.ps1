# Retry push to main with timeout handling
$maxRetries = 5
$retryCount = 0
$success = $false

Write-Host "🚀 Attempting to push to main branch..." -ForegroundColor Cyan

while ($retryCount -lt $maxRetries -and -not $success) {
    $retryCount++
    Write-Host "`n📡 Attempt $retryCount of $maxRetries..." -ForegroundColor Yellow
    
    try {
        # Try push with timeout
        $job = Start-Job -ScriptBlock { 
            Set-Location $using:PWD
            git push origin main 2>&1 
        }
        
        # Wait for 30 seconds
        $completed = Wait-Job $job -Timeout 30
        
        if ($completed) {
            $output = Receive-Job $job
            
            if ($output -match "Everything up-to-date" -or $output -match "main -> main") {
                Write-Host "✅ PUSH SUCCESSFUL!" -ForegroundColor Green
                Write-Host $output
                $success = $true
            } else {
                Write-Host "⚠️  Push returned: $output" -ForegroundColor Yellow
            }
        } else {
            Write-Host "❌ Timeout after 30 seconds" -ForegroundColor Red
            Stop-Job $job
        }
        
        Remove-Job $job -Force
    }
    catch {
        Write-Host "❌ Error: $_" -ForegroundColor Red
    }
    
    if (-not $success -and $retryCount -lt $maxRetries) {
        Write-Host "⏳ Waiting 5 seconds before retry..." -ForegroundColor Yellow
        Start-Sleep -Seconds 5
    }
}

if ($success) {
    Write-Host "`n🎉 Successfully pushed to main!" -ForegroundColor Green
    Write-Host "🌐 Check: https://github.com/sayyedtanveer/MedTrack" -ForegroundColor Cyan
} else {
    Write-Host "`n❌ Failed to push after $maxRetries attempts" -ForegroundColor Red
    Write-Host "📝 Commit is saved locally: fd5d7dc" -ForegroundColor Yellow
    Write-Host "💡 Try manually: git push origin main" -ForegroundColor Yellow
}
