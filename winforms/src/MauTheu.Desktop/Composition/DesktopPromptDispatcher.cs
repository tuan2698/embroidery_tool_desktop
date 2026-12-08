namespace MauTheu.Desktop.Composition;

/// <summary>
/// Marshals async confirmation prompts safely, failing closed on cancellation,
/// window teardown/invalidation, missing UI, or reentrant prompts.
/// Mirrors Phase C WinForms UiThreadPromptDispatcher guarantees for Avalonia.
/// </summary>
public sealed class DesktopPromptDispatcher(Func<bool> canAcceptPrompt)
{
    private readonly object gate = new();
    private TaskCompletionSource<bool>? pending;
    private long generation;

    public void Invalidate()
    {
        TaskCompletionSource<bool>? toCancel;
        lock (gate)
        {
            generation++;
            toCancel = pending;
            pending = null;
        }
        toCancel?.TrySetResult(false);
    }

    public async Task<bool> ConfirmAsync(Func<CancellationToken, Task<bool>> showPromptAsync, CancellationToken cancellationToken)
    {
        if (cancellationToken.IsCancellationRequested || !canAcceptPrompt())
            return false;

        TaskCompletionSource<bool> completion = new(TaskCreationOptions.RunContinuationsAsynchronously);
        long myGeneration;
        lock (gate)
        {
            if (pending is not null)
                return false;
            pending = completion;
            myGeneration = generation;
        }

        using CancellationTokenRegistration cancelRegistration = cancellationToken.Register(
            state => CancelPending((TaskCompletionSource<bool>)state!),
            completion);
        try
        {
            if (cancellationToken.IsCancellationRequested || !canAcceptPrompt() || !IsCurrent(completion, myGeneration))
            {
                CancelPending(completion);
                return false;
            }

            bool approved;
            try
            {
                approved = await showPromptAsync(cancellationToken).ConfigureAwait(false);
            }
            catch (OperationCanceledException)
            {
                CancelPending(completion);
                return false;
            }
            catch (Exception error) when (error is ObjectDisposedException or InvalidOperationException)
            {
                CancelPending(completion);
                return false;
            }

            bool granted = approved
                && !cancellationToken.IsCancellationRequested
                && canAcceptPrompt()
                && IsCurrent(completion, myGeneration);
            CompletePending(completion, granted);
            return await completion.Task.ConfigureAwait(false);
        }
        finally
        {
            ReleasePending(completion);
        }
    }

    private bool IsCurrent(TaskCompletionSource<bool> completion, long expectedGeneration)
    {
        lock (gate)
        {
            return ReferenceEquals(pending, completion) && generation == expectedGeneration;
        }
    }

    private void CancelPending(TaskCompletionSource<bool> completion)
    {
        ReleasePending(completion);
        completion.TrySetResult(false);
    }

    private void CompletePending(TaskCompletionSource<bool> completion, bool result)
    {
        ReleasePending(completion);
        completion.TrySetResult(result);
    }

    private void ReleasePending(TaskCompletionSource<bool> completion)
    {
        lock (gate)
        {
            if (ReferenceEquals(pending, completion))
                pending = null;
        }
    }
}
