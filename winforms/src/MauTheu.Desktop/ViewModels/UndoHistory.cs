namespace MauTheu.Desktop.ViewModels;

/// <summary>
/// Bounded immutable-snapshot undo/redo stack for ViewModel/application document edits.
/// </summary>
public sealed class UndoHistory<TState>(int maxDepth = 64)
{
    private readonly LinkedList<TState> undoStack = [];
    private readonly Stack<TState> redoStack = [];

    public bool CanUndo => undoStack.Count > 0;
    public bool CanRedo => redoStack.Count > 0;
    public int UndoCount => undoStack.Count;
    public int RedoCount => redoStack.Count;

    public void Record(TState previousState)
    {
        undoStack.AddLast(previousState);
        while (undoStack.Count > maxDepth)
            undoStack.RemoveFirst();
        redoStack.Clear();
    }

    public bool TryUndo(TState currentState, out TState restored)
    {
        if (undoStack.Last is null)
        {
            restored = currentState;
            return false;
        }
        restored = undoStack.Last.Value;
        undoStack.RemoveLast();
        redoStack.Push(currentState);
        return true;
    }

    public bool TryRedo(TState currentState, out TState restored)
    {
        if (redoStack.Count == 0)
        {
            restored = currentState;
            return false;
        }
        restored = redoStack.Pop();
        undoStack.AddLast(currentState);
        return true;
    }

    public void Clear()
    {
        undoStack.Clear();
        redoStack.Clear();
    }
}
