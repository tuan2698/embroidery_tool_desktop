namespace MauTheu.WinForms;

/// <summary>
/// Marshals owner-bound confirmation prompts onto the form's UI thread asynchronously,
/// failing closed on cancellation, handle invalidation/teardown, missing UI, or reentrancy.
/// </summary>
internal sealed class UiThreadPromptDispatcher(Func<bool> canAcceptPrompt, Func<Action, bool> postToUiThread)
{
    private readonly object gate = new();
    private TaskCompletionSource<bool>? pending;
    private long generation;

    /// <summary>
    /// Fails closed any pending confirmation immediately (for example from OnHandleDestroyed or Dispose)
    /// and advances the handle generation so stale queued callbacks or late dialog returns cannot grant consent.
    /// </summary>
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

    public async Task<bool> ConfirmAsync(Func<bool> showPromptOnUiThread, CancellationToken cancellationToken)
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

            bool posted;
            try
            {
                posted = postToUiThread(() =>
                {
                    if (completion.Task.IsCompleted || cancellationToken.IsCancellationRequested
                        || !canAcceptPrompt() || !IsCurrent(completion, myGeneration))
                    {
                        CancelPending(completion);
                        return;
                    }

                    bool approved;
                    try
                    {
                        approved = showPromptOnUiThread();
                    }
                    catch (Exception error) when (error is ObjectDisposedException or InvalidOperationException)
                    {
                        CancelPending(completion);
                        return;
                    }

                    bool granted = approved
                        && !cancellationToken.IsCancellationRequested
                        && canAcceptPrompt()
                        && IsCurrent(completion, myGeneration);
                    CompletePending(completion, granted);
                });
            }
            catch (Exception error) when (error is ObjectDisposedException or InvalidOperationException)
            {
                posted = false;
            }

            if (!posted)
            {
                CancelPending(completion);
                return false;
            }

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
