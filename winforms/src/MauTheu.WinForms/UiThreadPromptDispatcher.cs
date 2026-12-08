namespace MauTheu.WinForms;

/// <summary>
/// Marshals owner-bound confirmation prompts onto the form's UI thread asynchronously,
/// failing closed on cancellation, form teardown, missing handle/UI, or reentrancy.
/// </summary>
internal sealed class UiThreadPromptDispatcher(Func<bool> canAcceptPrompt, Func<Action, bool> postToUiThread)
{
    private int active;

    public async Task<bool> ConfirmAsync(Func<bool> showPromptOnUiThread, CancellationToken cancellationToken)
    {
        if (cancellationToken.IsCancellationRequested || !canAcceptPrompt())
            return false;

        if (Interlocked.Exchange(ref active, 1) != 0)
            return false;

        TaskCompletionSource<bool> completion = new(TaskCreationOptions.RunContinuationsAsynchronously);
        using CancellationTokenRegistration cancelRegistration = cancellationToken.Register(
            static state => ((TaskCompletionSource<bool>)state!).TrySetResult(false),
            completion);
        try
        {
            if (cancellationToken.IsCancellationRequested || !canAcceptPrompt())
            {
                completion.TrySetResult(false);
                return false;
            }

            bool posted;
            try
            {
                posted = postToUiThread(() =>
                {
                    if (completion.Task.IsCompleted || cancellationToken.IsCancellationRequested || !canAcceptPrompt())
                    {
                        completion.TrySetResult(false);
                        return;
                    }

                    bool approved;
                    try
                    {
                        approved = showPromptOnUiThread();
                    }
                    catch (Exception error) when (error is ObjectDisposedException or InvalidOperationException)
                    {
                        completion.TrySetResult(false);
                        return;
                    }

                    completion.TrySetResult(approved && !cancellationToken.IsCancellationRequested && canAcceptPrompt());
                });
            }
            catch (Exception error) when (error is ObjectDisposedException or InvalidOperationException)
            {
                posted = false;
            }

            if (!posted)
            {
                completion.TrySetResult(false);
                return false;
            }

            return await completion.Task.ConfigureAwait(false);
        }
        finally
        {
            Volatile.Write(ref active, 0);
        }
    }
}
