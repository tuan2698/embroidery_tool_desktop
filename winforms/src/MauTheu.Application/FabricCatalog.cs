using MauTheu.Domain;

namespace MauTheu.Application;

public static class FabricCatalog
{
    public static IReadOnlyList<FabricPreset> TrialPresets { get; } = Array.AsReadOnly<FabricPreset>(
    [
        new("Cotton dệt thoi", 0.40m, "Khởi điểm cho vải ổn định. Lớp lót nhẹ theo bề rộng của vùng."),
        new("Polo / piqué", 0.45m, "Thử cut-away và lót viền. Vùng rộng có thể cần thêm zigzag."),
        new("Jersey / thun co giãn", 0.45m, "Thử cut-away mềm, giữ vải ở trạng thái tự nhiên khi căng khung."),
        new("Denim / twill dày", 0.45m, "Thử mật độ thoáng. Tránh nhiều lớp đè lên đường may dày."),
        new("Fleece / nỉ lông", 0.50m, "Thử cut-away và topping tan trong nước để chỉ nổi trên lông."),
        new("Terry / khăn bông", 0.50m, "Thử topping tan trong nước và lớp lót đủ giữ mũi trên vòng sợi.")
    ]);
}
