namespace MauTheu.Desktop.Localization;

internal static class DesktopStringCatalog
{
    private static readonly Dictionary<string, (string En, string Vi)> Entries = new(StringComparer.Ordinal)
    {
        // Window & Top Command Bar
        ["AppTitle"] = ("Mẫu Thêu — Embroidery Studio", "Mẫu Thêu — Phần mềm Thêu Vi tính"),
        ["OpenFile"] = ("Open…", "Mở tệp…"),
        ["OpenFileTip"] = ("Open artwork (PNG/JPG/SVG/PDF/DXF), project (.mtheu), or stitch file (PES/DST/JEF/EXP/VP3/HUS/XXX/U01)", "Mở ảnh (PNG/JPG/SVG/PDF/DXF), dự án (.mtheu) hoặc file thêu (PES/DST/JEF/EXP/VP3/HUS/XXX/U01)"),
        ["SaveProject"] = ("Save .mtheu", "Lưu .mtheu"),
        ["ExportAction"] = ("Export…", "Xuất tệp…"),
        ["OpenGeneratedStitches"] = ("Simulate Stitches", "Mô phỏng mũi"),
        ["ExportSvgOutlines"] = ("Export SVG", "Xuất SVG"),
        ["ProductionSheetPdf"] = ("Production PDF", "Phiếu thêu PDF"),
        ["TransferToSoftware"] = ("Draw to PE-DESIGN / Wilcom", "Vẽ vào PE-DESIGN / Wilcom"),
        ["TransferWindowsOnly"] = ("Direct transfer requires Windows with PE-DESIGN 11 / Wilcom.", "Vẽ trực tiếp chỉ hỗ trợ trên Windows có cài PE-DESIGN 11 / Wilcom."),
        ["Undo"] = ("Undo", "Hoàn tác"),
        ["Redo"] = ("Redo", "Làm lại"),
        ["LightMode"] = ("Light", "Sáng"),
        ["DarkMode"] = ("Dark", "Tối"),
        ["WilcomWorkflow"] = ("Wilcom Guide", "Quy trình Wilcom"),
        ["WilcomHandoffText"] = (
            "Wilcom .EMB is a proprietary binary format and is never fake-written. Export from Wilcom as .DST (+ .EDR) or .PES v6 to edit stitches here, or export .SVG outlines here to digitize in Wilcom.",
            "Định dạng .EMB của Wilcom là định dạng đóng độc quyền nên không ghi giả nhị phân. Hãy xuất .DST (+ .EDR) hoặc .PES v6 từ Wilcom để mở sửa tại đây, hoặc xuất đường bao .SVG để số hóa trong Wilcom."
        ),
        ["LanguageSaveError"] = (
            "The display language changed for this session. Check that the app can write to your local settings folder to save it.",
            "Ngôn ngữ đã đổi trong phiên này. Kiểm tra quyền ghi vào thư mục cài đặt cá nhân để lưu lựa chọn."
        ),

        // Mode Badges & Banners
        ["BadgeObject"] = ("OBJECT MODE", "CHẾ ĐỘ ĐỐI TƯỢNG"),
        ["BadgeColoredStitch"] = ("STITCH · COLORED", "MŨI THÊU · CÓ MÀU"),
        ["BadgeIndustrialStitch"] = ("STITCH · INDUSTRIAL", "MŨI THÊU · CÔNG NGHIỆP"),
        ["BannerObject"] = (
            "Parametric object document: edit fabric preset, size, region stitch types, density, underlay, and visibility.",
            "Tài liệu đối tượng tham số: chỉnh loại vải, kích thước, loại mũi từng vùng, mật độ, lớp lót và ẩn/hiện vùng."
        ),
        ["BannerColoredStitch"] = (
            "Colored stitch file ({0}): direct edits apply to stitch blocks. Use Re-digitize Block to estimate parametric regions.",
            "File điểm kim có màu ({0}): chỉnh sửa áp dụng trực tiếp trên khối mũi. Bấm Tái dựng vùng để ước tính lại đối tượng tham số."
        ),
        ["BannerIndustrialStitch"] = (
            "Industrial stitch file ({0}): color stops use machine STOP commands. Assign colors and export with .EDR/.INF + Production PDF.",
            "File điểm kim công nghiệp ({0}): chỉ lưu lệnh dừng đổi chỉ STOP. Hãy gán màu chỉ và xuất kèm .EDR/.INF + Phiếu thêu PDF."
        ),
        ["ReadOnlyFormatNotice"] = (
            "{0} is import-only. Edit blocks here and export to PES, DST, JEF, EXP, VP3, XXX, U01, or save as .mtheu.",
            "{0} chỉ hỗ trợ đọc (import-only). Hãy chỉnh sửa tại đây và xuất sang PES, DST, JEF, EXP, VP3, XXX, U01 hoặc lưu .mtheu."
        ),
        ["CompanionMissingNotice"] = (
            "No companion .EDR/.INF color file found — temporary display colors are used until you assign thread colors.",
            "Chưa có file màu đi kèm .EDR/.INF — đang dùng màu hiển thị tạm cho tới khi bạn gán màu chỉ."
        ),

        // Left Panel: Setup & Material
        ["PanelSetup"] = ("Input & Material", "Đầu vào & Vật liệu"),
        ["SourceDocument"] = ("Source File", "Tệp nguồn"),
        ["NoDocument"] = ("No file opened", "Chưa mở tệp nào"),
        ["Artwork"] = ("Source artwork", "Ảnh gốc"),
        ["TargetSoftware"] = ("Target Software", "Phần mềm đích"),
        ["PeDesign"] = ("PE-DESIGN 11", "PE-DESIGN 11"),
        ["Wilcom"] = ("Wilcom e2", "Wilcom e2"),
        ["DesignWidthMm"] = ("Design Width (mm)", "Chiều rộng mẫu (mm)"),
        ["QuickHoop"] = ("Hoop Preset", "Khung thêu chuẩn"),
        ["HoopNone"] = ("No hoop limit", "Không giới hạn khung"),
        ["FabricLabel"] = ("Fabric Preset (V2)", "Loại vải (Chuẩn V2)"),
        ["FabricCotton"] = ("Woven Cotton", "Cotton dệt thoi"),
        ["FabricPique"] = ("Polo / Piqué", "Polo / Piqué"),
        ["FabricJersey"] = ("Jersey / Stretch Knit", "Jersey / Thun co giãn"),
        ["FabricDenim"] = ("Heavy Denim / Twill", "Denim / Kaki dày"),
        ["FabricFleece"] = ("Fleece", "Fleece / Nỉ lông"),
        ["FabricTerry"] = ("Terry Cloth", "Terry / Khăn bông"),
        ["NoteCotton"] = ("Light underlay suited to region width.", "Lớp lót nhẹ theo bề rộng vùng."),
        ["NotePique"] = ("Cut-away backing + edge-run underlay.", "Keo cắt bỏ + lót viền Edge Run."),
        ["NoteJersey"] = ("Soft cut-away backing, hoop without stretching.", "Keo mềm cắt bỏ, căng khung không kéo giãn vải."),
        ["NoteDenim"] = ("Wider spacing, avoid thick seams.", "Khoảng hàng thoáng hơn, tránh chồng lên đường may dày."),
        ["NoteFleece"] = ("Cut-away backing + water-soluble topping.", "Keo cắt bỏ + màng tan nước giữ chỉ trên lông."),
        ["NoteTerry"] = ("Water-soluble topping + double underlay.", "Màng tan nước + lớp lót kép trên vòng sợi."),
        ["FabricMetrics"] = (
            "Tatami {0:0.00} mm · Satin {1:0.00} mm · Pull {2:0.00} mm · Overlap {3:0.00} mm · Underlay {4:0.00} mm",
            "Tatami {0:0.00} mm · Satin {1:0.00} mm · Bù co {2:0.00} mm · Chồng mép {3:0.00} mm · Lót {4:0.00} mm"
        ),
        ["AdvancedOptions"] = ("Advanced Analysis", "Tùy chọn nâng cao"),
        ["StitchType"] = ("Stitch Type", "Loại mũi"),
        ["Automatic"] = ("Automatic per region", "Tự động theo từng vùng"),
        ["Tatami"] = ("Tatami", "Tatami"),
        ["Fill"] = ("Fill Stitch", "Mũi phủ (Fill)"),
        ["Satin"] = ("Satin", "Satin"),
        ["PeSatin"] = ("Satin Stitch", "Mũi Satin"),
        ["Run"] = ("Run", "Mũi chạy"),
        ["PeRun"] = ("Running Stitch", "Mũi chạy"),
        ["Skipped"] = ("Skipped", "Bỏ qua"),
        ["FixedDirection"] = ("Fixed fill direction", "Đặt hướng cố định"),
        ["AngleDegrees"] = ("Angle (°)", "Góc (°)"),
        ["AnalyzeAction"] = ("Analyze Artwork", "Phân tích ảnh"),
        ["StopAction"] = ("Stop", "Dừng"),
        ["StoppingAction"] = ("Stopping…", "Đang dừng…"),

        // Stitch Mode Left Controls
        ["StitchModeTools"] = ("Stitch Document Tools", "Công cụ File Điểm kim"),
        ["ScalePreviewLabel"] = ("Resize Scale (%)", "Tỷ lệ đổi kích thước (%)"),
        ["ScaleResetLabel"] = ("100%", "100%"),
        ["ScaleWarningSafe"] = ("Within ±20% safe stitch-scale guideline.", "Trong ngưỡng đổi kích thước an toàn (±20%)."),
        ["ScaleWarningExceeds"] = (
            "Scaling a stitch file beyond ±20% ({0:0}%) distorts thread density (gaps or bulletproofing). Use Re-digitize Block instead.",
            "Đổi kích thước file điểm kim vượt quá ±20% ({0:0}%) sẽ làm thưa hoặc đóng cục chỉ. Nên dùng tính năng Tái dựng vùng."
        ),
        ["StatusStitchScaled"] = ("Scaled stitches to {0:0}% ({1:0.#} × {2:0.#} mm).", "Đã đổi tỷ lệ mũi sang {0:0}% ({1:0.#} × {2:0.#} mm)."),
        ["ThreadChartLabel"] = ("Thread Chart Matcher", "Bảng mã chỉ (Delta-E)"),
        ["MatchThreadAction"] = ("Match Selected Color", "Tra mã chỉ gần nhất"),
        ["ApplyThreadMatch"] = ("Apply Match", "Áp dụng mã chỉ"),

        // Target Export Profile
        ["TargetFormatProfile"] = ("Target Export Format", "Định dạng xuất đích"),
        ["TargetFormatLabel"] = ("Export Format", "Định dạng đích"),
        ["PesVersionLabel"] = ("PES Version", "Phiên bản PES"),
        ["PesV6Label"] = ("PES v6 (24-bit RGB)", "PES v6 (RGB 24-bit chuẩn)"),
        ["PesV1Label"] = ("PES v1 (Legacy 64-color PEC)", "PES v1 (Máy cũ 64 màu PEC)"),
        ["PesV1Warning"] = ("PES v1 quantizes RGB colors to the 64-color PEC palette.", "PES v1 sẽ lượng tử hóa màu sang bảng 64 màu PEC."),
        ["CompanionFileLabel"] = ("Companion Color File", "Tệp màu chỉ đi kèm"),
        ["CompanionNone"] = ("None", "Không xuất kèm"),
        ["CompanionEdr"] = (".EDR (Wilcom / Embird)", ".EDR (Wilcom / Embird)"),
        ["CompanionInf"] = (".INF (Industrial)", ".INF (Công nghiệp)"),
        ["PaletteQuantizationWarning"] = ("Target format uses a limited palette; colors may be quantized on export.", "Định dạng đích dùng bảng màu giới hạn; màu chỉ có thể được quy đổi gần nhất khi xuất."),
        ["MaxStitchLengthNotice"] = ("Target hardware max stitch length: {0:0.0} mm.", "Giới hạn chiều dài 1 mũi phần cứng của đích: {0:0.0} mm."),
        ["MaxStitchExceededWarning"] = ("Warning: {0} stitch segment(s) exceed {1:0.0} mm hardware limit.", "Cảnh báo: có {0} đoạn mũi vượt giới hạn phần cứng {1:0.0} mm."),
        ["HoopExceededWarning"] = ("Design ({0:0.#} × {1:0.#} mm) exceeds selected hoop ({2:0.#} × {3:0.#} mm).", "Mẫu ({0:0.#} × {1:0.#} mm) vượt khung đã chọn ({2:0.#} × {3:0.#} mm)."),

        // Center Canvas Toolbar & Simulator
        ["ViewSource"] = ("Original", "Ảnh gốc"),
        ["ViewVector"] = ("Region Plan", "Kế hoạch vùng"),
        ["ViewTrueView"] = ("3D TrueView", "Mô phỏng 3D"),
        ["ViewSplit"] = ("Split View", "So sánh Đôi"),
        ["FitCanvas"] = ("Fit", "Vừa khung"),
        ["ShowDirections"] = ("Directions", "Hướng mũi"),
        ["ShowGrid"] = ("Grid (mm)", "Lưới mm"),
        ["ShowTravel"] = ("Jumps/Trims", "Nhảy/Cắt chỉ"),
        ["SelectTool"] = ("Select & Edit", "Chọn sửa"),
        ["SelectToolTip"] = ("Click a visible region on the canvas to open its editor.", "Bấm vào một vùng hiện trên canvas để mở ngay bảng chỉnh."),
        ["HideTool"] = ("Hide Region", "Ẩn vùng"),
        ["HideToolTip"] = ("Click a region on the canvas to hide it (undoable).", "Bấm vào một vùng trên canvas để ẩn vùng nền thừa (hoàn tác được)."),
        ["ShowAllRegions"] = ("Show All ({0} hidden)", "Hiện tất cả ({0} đang ẩn)"),
        ["SplitSliderLabel"] = ("Split", "Thanh trượt"),
        ["StaleBanner"] = ("Settings changed. Analyze again to refresh the plan.", "Thông số đã đổi. Hãy bấm Phân tích lại để cập nhật kế hoạch."),
        ["SimplifiedBanner"] = ("Analysis simplified small details or near colors. Compare against Original.", "Phân tích đã giản lược một số chi tiết nhỏ hoặc màu gần nhau. Đối chiếu với Ảnh gốc."),
        ["EmptyCanvasHint"] = ("Open an artwork image, .mtheu project, or embroidery stitch file to begin.", "Mở tệp ảnh, dự án .mtheu hoặc file thêu máy để bắt đầu."),
        ["SimulatorPlay"] = ("Play", "Phát"),
        ["SimulatorPause"] = ("Pause", "Tạm dừng"),
        ["SimulatorStepBack"] = ("-1", "-1"),
        ["SimulatorStepForward"] = ("+1", "+1"),
        ["SimulatorReset"] = ("Reset", "Về đầu"),
        ["SimulatorSpeed"] = ("SPM", "Mũi/phút"),
        ["SimulatorStatus"] = ("Stitch {0:N0}/{1:N0} · Cmd {2:N0}/{3:N0}", "Mũi {0:N0}/{1:N0} · Lệnh {2:N0}/{3:N0}"),
        ["SimulatorStop"] = ("Stop #{0}", "Khối #{0}"),
        ["SimulatorStopTemp"] = ("Stop #{0} (temp)", "Khối #{0} (màu tạm)"),
        ["SimulatorStageUnderlay"] = ("Underlay", "Lớp lót"),
        ["SimulatorStageCover"] = ("Cover", "Lớp phủ"),
        ["SimulatorStageUnknown"] = ("Stage: Unknown", "Lớp: Chưa rõ"),
        ["SimulatorUnavailable"] = ("Analyze & click Simulate Stitches (or open a stitch file) to run 3D TrueView & Stitch Simulator.", "Phân tích rồi bấm Mô phỏng mũi (hoặc mở file thêu) để xem 3D TrueView và Stitch Simulator."),

        // Right Panel: Sequence & Inspector
        ["TabSequence"] = ("Sequence", "Thứ tự thêu"),
        ["TabInspector"] = ("Inspector", "Thuộc tính"),
        ["RegionsHeading"] = ("Regions ({0})", "Các vùng ({0})"),
        ["BlocksHeading"] = ("Color Blocks ({0})", "Khối màu ({0})"),
        ["EmptySequence"] = ("No regions or stitch blocks loaded.", "Chưa có vùng hoặc khối mũi nào."),
        ["RegionLabel"] = ("Region #{0}", "Vùng #{0}"),
        ["BlockLabel"] = ("Stop #{0}", "Khối #{0}"),
        ["NeedleLabel"] = ("Needle {0}", "Kim {0}"),
        ["UnknownThread"] = ("Unassigned", "Chưa gán màu"),
        ["HiddenTag"] = ("Hidden", "Đang ẩn"),
        ["EditedTag"] = ("Edited", "Đã chỉnh"),
        ["UnsavedDraftTag"] = ("Unsaved", "Chưa áp dụng"),
        ["EditRegionAction"] = ("Edit", "Chỉnh"),
        ["BackToSequence"] = ("← Sequence", "← Thứ tự"),
        ["ShapeCountFormat"] = ("{0} shape(s)", "{0} hình"),
        ["HiddenRegionInspectorNote"] = (
            "This region is currently hidden and excluded from simulation and export.",
            "Vùng này đang ẩn và không nằm trong mô phỏng hay tệp xuất."
        ),
        ["DraftSwitchRegionPrompt"] = (
            "Region #{0} has unapplied edits. Apply or discard before switching to Region #{1}?",
            "Vùng #{0} có thay đổi chưa áp dụng. Áp dụng hay bỏ nháp trước khi sang Vùng #{1}?"
        ),
        ["DraftClearSelectionPrompt"] = (
            "Region #{0} has unapplied edits. Apply or discard before clearing selection?",
            "Vùng #{0} có thay đổi chưa áp dụng. Áp dụng hay bỏ nháp trước khi bỏ chọn?"
        ),
        ["DraftHideRegionPrompt"] = (
            "Region #{0} has unapplied edits. Apply or discard before hiding it?",
            "Vùng #{0} có thay đổi chưa áp dụng. Áp dụng hay bỏ nháp trước khi ẩn vùng này?"
        ),
        ["DraftApplyAction"] = ("Apply", "Áp dụng"),
        ["DraftDiscardAction"] = ("Discard", "Bỏ nháp"),
        ["DraftStayAction"] = ("Stay", "Giữ lại"),
        ["VisibleAction"] = ("Hide", "Ẩn"),
        ["ShowAction"] = ("Show", "Hiện"),
        ["MoveUp"] = ("Up", "Lên"),
        ["MoveDown"] = ("Down", "Xuống"),
        ["AssignColor"] = ("Assign Color", "Gán màu"),
        ["RedigitizeBlock"] = ("Re-digitize Block", "Tái dựng vùng"),
        ["JumpListHeading"] = ("Jumps in Selected Block ({0})", "Mũi nhảy trong khối ({0})"),
        ["RemoveJump"] = ("Remove Jump", "Bỏ mũi nhảy"),
        ["SelectItemPrompt"] = ("Select a region or stitch block to inspect its parameters.", "Chọn một vùng hoặc khối mũi để xem và chỉnh thuộc tính."),
        ["InspectorLockedNotice"] = (
            "Parametric density/underlay parameters are locked in Stitch Mode. Click Re-digitize Block to estimate editable regions.",
            "Thông số mật độ/lớp lót bị khóa ở Chế độ Điểm kim. Bấm Tái dựng vùng để ước tính vùng đối tượng."
        ),

        // Region Settings Inspector
        ["RegionSpacing"] = ("Custom density / spacing (mm)", "Mật độ tùy chỉnh (mm)"),
        ["RegionRunLength"] = ("Max stitch length (mm)", "Chiều dài mũi tối đa (mm)"),
        ["RegionPull"] = ("Pull compensation (mm/side)", "Bù co chỉ (mm/bên)"),
        ["RegionUnderlay"] = ("Underlay", "Lớp lót (Underlay)"),
        ["RegionUnderlayAuto"] = ("Auto", "Tự động"),
        ["RegionUnderlayOn"] = ("On", "Bật"),
        ["RegionUnderlayOff"] = ("Off", "Tắt"),
        ["RegionProgression"] = ("Fill progression", "Hướng tiến vùng phủ"),
        ["FillAutomatic"] = ("Automatic", "Tự động"),
        ["FillLeftToRight"] = ("Left to right", "Trái sang phải"),
        ["FillTopToBottom"] = ("Top to bottom", "Trên xuống dưới"),
        ["RegionCustomAngle"] = ("Custom stitch angle (°)", "Góc mũi tùy chỉnh (°)"),
        ["RegionApply"] = ("Apply Settings", "Áp dụng"),
        ["RegionReset"] = ("Reset Defaults", "Về mặc định"),
        ["RegionSettingsApplied"] = ("Region settings updated.", "Đã cập nhật thông số vùng."),
        ["RegionEstimateSummary"] = ("{0} · {1} paths · {2} rings", "{0} · {1} đường · {2} vòng"),

        // Status & Metrics
        ["StatusReady"] = ("Ready.", "Sẵn sàng."),
        ["StatusLoading"] = ("Loading file…", "Đang mở tệp…"),
        ["StatusAnalyzing"] = ("Analyzing artwork offline…", "Đang phân tích ảnh trên máy…"),
        ["StatusCancelling"] = ("Cancelling operation…", "Đang dừng thao tác…"),
        ["StatusCancelled"] = ("Operation cancelled. Your inputs and document were kept.", "Đã dừng thao tác. Dữ liệu và thông số của bạn vẫn được giữ nguyên."),
        ["StatusTimeout"] = ("Operation timed out. Try again or use simpler artwork.", "Thao tác quá thời gian. Hãy thử lại hoặc dùng ảnh đơn giản hơn."),
        ["StatusAnalysisComplete"] = ("Analysis complete. Select a region to inspect or simulate stitches.", "Phân tích hoàn tất. Chọn vùng để chỉnh sửa hoặc bấm Mô phỏng mũi."),
        ["StatusProjectSaved"] = ("Saved project {0}.", "Đã lưu dự án {0}."),
        ["StatusExported"] = ("Exported {0}.", "Đã xuất tệp {0}."),
        ["StatusProductionSheetSaved"] = ("Saved production sheet {0}.", "Đã lưu phiếu thêu PDF {0}."),
        ["StatusRegionHidden"] = ("Hidden region #{0}. Press Undo to restore.", "Đã ẩn vùng #{0}. Bấm Hoàn tác để khôi phục."),
        ["StatusRegionShown"] = ("Restored region #{0}.", "Đã hiện lại vùng #{0}."),
        ["StatusAllRegionsShown"] = ("All hidden regions restored.", "Đã hiện lại toàn bộ các vùng đang ẩn."),
        ["StatusTransferSuccess"] = ("Pattern transferred to {0}. Inspect and save there.", "Đã gửi mẫu vào {0}. Hãy kiểm tra và lưu trong phần mềm đích."),
        ["MetricsSummary"] = (
            "Size: {0} · Stitches: {1} · Colors: {2} · Trims: {3} · Jumps: {4} · Est. time: {5}",
            "Khổ: {0} · Số mũi: {1} · Màu: {2} · Cắt chỉ: {3} · Nhảy: {4} · Dự kiến: {5}"
        ),
        ["MetricsRegionsSummary"] = (
            "Size: {0:0.#} × {1:0.#} mm · Regions: {2:N0} · Objects: {3:N0} · Colors: {4:N0}",
            "Khổ: {0:0.#} × {1:0.#} mm · Vùng: {2:N0} · Đối tượng: {3:N0} · Màu: {4:N0}"
        ),
        ["EstimatedMinutes"] = ("~{0:0.#} min", "~{0:0.#} phút"),
        ["Dash"] = ("—", "—"),

        // Phase C Errors & Diagnostics (exact semantics)
        ["ImageFormat"] = ("Choose a supported artwork file.", "Hãy chọn một tệp ảnh được hỗ trợ."),
        ["ImageMissing"] = ("Could not find “{0}”. Choose the file again.", "Không tìm thấy “{0}”. Hãy chọn lại tệp."),
        ["ImageUnreadable"] = ("Could not read “{0}”. Re-export it as PNG or SVG, or choose another file.", "Không đọc được “{0}”. Xuất lại ảnh ở dạng PNG/SVG hoặc chọn tệp khác."),
        ["ImageEmpty"] = ("No visible artwork remained after background removal.", "Không còn hình sau khi bỏ nền."),
        ["SvgVectorUnavailable"] = ("This build needs the optional vector reader to digitize clean SVG artwork.", "Phiên bản này cần bộ đọc vector tùy chọn để số hóa ảnh SVG thuần vector."),
        ["ImageTooSmall"] = ("The artwork is too small or thin to analyze.", "Ảnh quá nhỏ hoặc mảnh để phân tích."),
        ["HeightLimit"] = ("The resulting height exceeds {0} mm. Reduce the width.", "Chiều cao vượt {0} mm. Hãy giảm chiều rộng."),
        ["NoRegions"] = ("No regions large enough to embroider were found.", "Không tìm thấy vùng đủ lớn để thêu."),
        ["ModelUnavailable"] = ("The local model is missing or incompatible.", "Model local bị thiếu hoặc không tương thích."),
        ["RunnerUnavailable"] = ("The local Python runner could not start.", "Không khởi động được bộ chạy Python trên máy."),
        ["InvalidResult"] = ("The preview runner returned invalid data.", "Bộ chạy xem trước trả dữ liệu không hợp lệ."),
        ["AnalysisFailed"] = ("Analysis could not finish. Try again or choose simpler artwork.", "Không hoàn tất được phân tích. Thử lại hoặc chọn ảnh đơn giản hơn."),
        ["PickNewOutput"] = ("Choose a new output file path that does not overwrite the source.", "Hãy chọn đường dẫn tệp đầu ra mới, không ghi đè tệp nguồn."),

        // Phase C PES Diagnostics & Consent
        ["PesDiagReasonNoFillRows"] = ("too narrow for fill rows", "quá hẹp để tạo hàng mũi"),
        ["PesDiagReasonNoGridMotion"] = ("smaller than PES grid step", "nhỏ hơn bước lưới PES"),
        ["PesDiagReasonUnsafeGeometry"] = ("invalid region geometry", "hình học vùng không hợp lệ"),
        ["PesDiagOmittedItem"] = ("Region {0} ({1}, {2}): omitted — {3}", "Vùng {0} ({1}, {2}): bị bỏ qua — {3}"),
        ["PesDiagFallbackItem"] = ("Region {0} ({1}, {2} -> {3}): recovered — {4}", "Vùng {0} ({1}, {2} -> {3}): chuyển mũi dự phòng — {4}"),
        ["PesDiagSingleRegion"] = ("Region {0} ({1})", "Vùng {0} ({1})"),
        ["PesExportFallbackAdvisory"] = ("Recovered {0} small region(s) with fallback stitches: {1}", "Đã phục hồi {0} vùng nhỏ bằng mũi dự phòng: {1}"),
        ["PesExportPartialSavedNotice"] = ("Partial export confirmed — {0} region(s) omitted: {1}", "Đã xác nhận xuất một phần — bỏ qua {0} vùng: {1}"),
        ["PesConfirmPartialTitle"] = ("Confirm Partial PES Export", "Xác nhận xuất PES một phần"),
        ["PesConfirmPartialBody"] = (
            "{0} small region(s) cannot generate valid stitches at this size and will be omitted if you continue:{1}{1}{2}{1}{1}Continue without those region(s)? Choose No to keep the destination unchanged.",
            "Có {0} vùng nhỏ không sinh được mũi hợp lệ ở khổ này và sẽ bị bỏ qua nếu bạn tiếp tục:{1}{1}{2}{1}{1}Tiếp tục xuất mà không có các vùng trên? Chọn Không để giữ nguyên tệp đích."
        ),
        ["ConfirmLossyTitle"] = ("Confirm Lossy Format Export", "Xác nhận chuyển đổi có mất dữ liệu"),
        ["ConfirmLossyBody"] = (
            "{0}\n\nAllow these format changes and export?",
            "{0}\n\nChấp nhận các thay đổi trên và xuất tệp?"
        ),
        ["DrawIssuePesPartialExportBlocked"] = (
            "Export stopped because one or more small regions cannot generate stitches at this size.",
            "Đã dừng xuất vì một hoặc nhiều vùng nhỏ không sinh được mũi ở khổ này."
        ),
        ["DrawIssuePesEmptyTatami"] = ("A Tatami shape is too small to generate stitches.", "Có hình Tatami quá nhỏ để tạo mũi."),
        ["DrawIssuePesEmptyEditedRegion"] = ("An edited region produced no stitches. Adjust its settings or reset to defaults.", "Một vùng đã chỉnh không tạo được mũi. Hãy điều chỉnh hoặc đưa về mặc định."),
        ["DrawIssuePesNoValidStitches"] = ("No valid stitches could be generated at this size.", "Không sinh được mũi hợp lệ ở khổ này."),
        ["DrawIssuePesPresetMismatch"] = ("The runner did not confirm the selected fabric spacing.", "Bộ chạy chưa xác nhận khoảng cách hàng theo loại vải."),
        ["DrawIssuePesRegionSettingsMismatch"] = ("The runner did not confirm the edited region settings.", "Bộ chạy chưa xác nhận thông số vùng đã chỉnh."),
        ["DrawIssuePesSaveFailed"] = ("Could not save the PES file.", "Không lưu được tệp PES."),
        ["DrawIssueTargetWindow"] = ("Open a design in {0} and close its dialogs, then try again.", "Mở một thiết kế trong {0} và đóng hộp thoại của phần mềm rồi thử lại."),
        ["DrawIssueWindowsRequired"] = ("Direct transfer into embroidery software requires Windows.", "Vẽ trực tiếp vào phần mềm thêu chỉ hỗ trợ trên Windows."),
        ["DrawIssueAutomationFailed"] = ("The export or transfer worker failed unexpectedly.", "Bộ chạy xuất hoặc gửi mẫu kết thúc bất thường."),
        ["DialogYes"] = ("Continue", "Tiếp tục"),
        ["DialogNo"] = ("Cancel", "Hủy"),
        ["DialogOk"] = ("OK", "Đóng"),
        ["AssignColorTitle"] = ("Assign Thread Color", "Gán màu chỉ"),
        ["HexColorPrompt"] = ("Enter hex color (#RRGGBB):", "Nhập mã màu hex (#RRGGBB):"),
    };

    public static string Get(string key, bool vietnamese) =>
        Entries.TryGetValue(key, out var pair)
            ? (vietnamese ? pair.Vi : pair.En)
            : key;
}
