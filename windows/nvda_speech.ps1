$ErrorActionPreference = "Stop"
$ControllerPath = Join-Path $env:LOCALAPPDATA "Fish\nvdaControllerClient.dll"
if (-not (Test-Path $ControllerPath)) {
    [Console]::Out.WriteLine("ERROR`tcontroller DLL missing at $ControllerPath")
    [Console]::Out.Flush()
    exit 3
}

$source = @'
using System;
using System.Runtime.InteropServices;

public static class NvdaController {
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern bool SetDllDirectory(string path);
    [DllImport("nvdaControllerClient.dll", CallingConvention = CallingConvention.StdCall)]
    public static extern uint nvdaController_testIfRunning();
    [DllImport("nvdaControllerClient.dll", CallingConvention = CallingConvention.StdCall, CharSet = CharSet.Unicode)]
    public static extern uint nvdaController_speakText(string text);
    [DllImport("nvdaControllerClient.dll", CallingConvention = CallingConvention.StdCall)]
    public static extern uint nvdaController_cancelSpeech();
    [DllImport("nvdaControllerClient.dll", CallingConvention = CallingConvention.StdCall, CharSet = CharSet.Unicode)]
    public static extern uint nvdaController_brailleMessage(string text);
}
'@

try {
    Add-Type -TypeDefinition $source
    $directory = Split-Path -Parent $ControllerPath
    if (-not [NvdaController]::SetDllDirectory($directory)) {
        [Console]::Out.WriteLine("ERROR`tSetDllDirectory failed: $([Runtime.InteropServices.Marshal]::GetLastWin32Error())")
        [Console]::Out.Flush()
        exit 4
    }
    $running = [NvdaController]::nvdaController_testIfRunning()
    if ($running -ne 0) {
        [Console]::Out.WriteLine("ERROR`tNVDA testIfRunning returned Windows error $running")
        [Console]::Out.Flush()
        exit 2
    }
} catch {
    [Console]::Out.WriteLine("ERROR`tcontroller initialization failed: $($_.Exception.Message)")
    [Console]::Out.Flush()
    exit 5
}

[Console]::InputEncoding = [Text.Encoding]::UTF8
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Console]::Out.WriteLine("READY`t0")
[Console]::Out.Flush()

while (($line = [Console]::In.ReadLine()) -ne $null) {
    $parts = $line.Split("`t", 2)
    $eventName = $parts[0]
    try {
        if ($parts.Count -ne 2) { throw "malformed request" }
        $text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($parts[1]))
        $cancel = [NvdaController]::nvdaController_cancelSpeech()
        $spoken = [NvdaController]::nvdaController_speakText($text)
        $braille = [NvdaController]::nvdaController_brailleMessage($text)
        [Console]::Out.WriteLine("ACK`t$eventName`tcancel=$cancel`tspeak=$spoken`tbraille=$braille")
    } catch {
        [Console]::Out.WriteLine("NACK`t$eventName`t$($_.Exception.Message)")
    }
    [Console]::Out.Flush()
}
