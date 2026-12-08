using MauTheu.Domain;

namespace MauTheu.Application;

public sealed record ExternalEmbroideryWindow(
    nint Handle,
    int ProcessId,
    string Title,
    string Executable,
    TargetSoftware Target);

public interface IExternalEmbroideryTransfer
{
    bool IsSupported { get; }

    IReadOnlyList<ExternalEmbroideryWindow> FindWindows(TargetSoftware target);

    Task<DrawIssue> ImportAsync(
        ExternalEmbroideryWindow destination,
        TargetSoftware target,
        string pesPath,
        CancellationToken cancellationToken);
}
