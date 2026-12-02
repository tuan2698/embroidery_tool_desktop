using System.Diagnostics;
using System.Globalization;
using System.Text;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.Infrastructure;

public sealed class PythonPreviewEngine(string runnerDirectory) : IPreviewEngine
{
    private readonly string? pythonExecutable;

    internal PythonPreviewEngine(string runnerDirectory, string? pythonExecutable) : this(runnerDirectory)
    {
        this.pythonExecutable = pythonExecutable;
    }

    public async Task<EmbroideryPlan> AnalyzeAsync(PreviewRequest request, CancellationToken cancellationToken)
    {
        if (!File.Exists(request.ArtworkPath))
            throw new FileNotFoundException("Không tìm thấy ảnh đã chọn.", request.ArtworkPath);
        ProcessStartInfo startInfo = BuildCommand(runnerDirectory, request, pythonExecutable);
        if (!File.Exists(startInfo.FileName) || !File.Exists(Path.Combine(runnerDirectory, "ve_theu.py")))
            throw new InvalidOperationException("Thiếu bộ chạy model. Hãy giải nén toàn bộ gói WinForms.");

        using Process process = Process.Start(startInfo)
            ?? throw new InvalidOperationException("Không khởi động được model local.");
        Task<string> stdout = process.StandardOutput.ReadToEndAsync();
        Task<string> stderr = process.StandardError.ReadToEndAsync();
        try
        {
            await process.WaitForExitAsync(cancellationToken);
        }
        catch (OperationCanceledException)
        {
            if (!process.HasExited)
            {
                try { process.Kill(entireProcessTree: true); }
                catch (InvalidOperationException) when (process.HasExited) { }
            }
            await process.WaitForExitAsync();
            await Task.WhenAll(stdout, stderr);
            throw;
        }

        string json = await stdout;
        string diagnostics = (await stderr).Trim();
        if (process.ExitCode != 0)
            throw new InvalidOperationException(diagnostics.Length > 0 ? diagnostics : $"Model dừng với mã {process.ExitCode}.");
        return PythonPlanContract.Decode(json);
    }

    internal static ProcessStartInfo BuildCommand(string runner, PreviewRequest request, string? pythonExecutable = null)
    {
        ProcessStartInfo start = new(pythonExecutable ?? Path.Combine(runner, "runtime", "python.exe"))
        {
            WorkingDirectory = runner,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
            CreateNoWindow = true
        };
        string software = request.Software == TargetSoftware.Wilcom ? "wilcom" : "pe-design";
        string stitch = request.StitchOverride?.ToString().ToUpperInvariant() ?? "auto";
        string script = Path.Combine(runner, "ve_theu.py");
        foreach (string argument in new[] { "-B", "-X", "utf8", script, request.ArtworkPath, "--app", software,
                                          "--width-mm", request.WidthMm.ToString(CultureInfo.InvariantCulture),
                                          "--stitch", stitch, "--plan" })
            start.ArgumentList.Add(argument);

        if (request.AngleOverride is { } angle)
        {
            start.ArgumentList.Add("--fill-angle");
            start.ArgumentList.Add(angle.ToString(CultureInfo.InvariantCulture));
        }
        return start;
    }
}
