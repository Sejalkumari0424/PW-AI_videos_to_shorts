# Monitor job status every 2 minutes
$jobId = "7be5d92d-55bc-420e-b748-147c77f0dce4"
$apiUrl = "http://127.0.0.1:8080/api/status/$jobId"

Write-Host "Starting status monitor for job: $jobId`n"

$iteration = 0
while ($true) {
    $iteration++
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    
    try {
        $response = Invoke-WebRequest -Uri $apiUrl -Method Get -UseBasicParsing
        $json = $response.Content | ConvertFrom-Json
        
        Write-Host "[$timestamp] Iteration $iteration"
        Write-Host "  Status: $($json.status)"
        Write-Host "  Progress: $($json.progress)%"
        Write-Host "  Message: $($json.message)"
        Write-Host "  Clips Found: $($json.clips_count)"
        Write-Host "  Rendered: $($json.rendered_count)"
        
        if ($json.error) {
            Write-Host "  ERROR: $($json.error)" -ForegroundColor Red
            break
        }
        
        if ($json.status -eq "completed") {
            Write-Host "`n✓ PIPELINE COMPLETED!" -ForegroundColor Green
            break
        }
        
        if ($json.status -eq "failed") {
            Write-Host "`n✗ PIPELINE FAILED!" -ForegroundColor Red
            break
        }
        
    } catch {
        Write-Host "  Error connecting to API: $($_.Exception.Message)" -ForegroundColor Yellow
    }
    
    Write-Host ""
    Start-Sleep -Seconds 120
}
