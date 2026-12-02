# SRS-first — Code song song với gate

Chế độ cho phép bắt đầu Development khi đã có SRS đủ để code, không chờ G1, G2, G3 được duyệt. SRS là nguồn yêu cầu chuẩn (single source of truth). Prototype, nếu có, chỉ là tài liệu tham khảo giao diện. Công việc được chia theo màn hình nghiệp vụ, rồi phân rã tiếp thành task. Hồ sơ của từng giai đoạn vẫn được lập và trình duyệt song song; code được cập nhật theo kết quả duyệt.

Cấu hình và người được bật: xem [Delivery Modes](README.md).

## 1. Điều kiện áp dụng

- `delivery.mode: srs_first` trong `.ai-sdlc/project.yaml` và `delivery.decision_ref` trỏ tới quyết định `Accepted` trong decision log. Quyết định còn `Proposed` thì vẫn áp dụng `standard`.
- Có SRS với phiên bản xác định, khai báo trong `delivery.srs_first.sources.srs`. **SRS là bắt buộc.**
- Prototype là tùy chọn. Nếu dùng, khai báo trong `delivery.srs_first.sources.prototype` kèm phiên bản.
- Các màn hình nghiệp vụ cần làm được liệt kê rõ trong SRS.

Thiếu điều kiện nào thì quay về [development readiness](../../04-development/checklists/development-readiness.md) của chế độ `standard`.

## 2. Quy trình 7 bước

Chạy theo thứ tự. Bước 2 luôn chạy; phần đối chiếu prototype chỉ làm khi project khai báo prototype. Mẫu prompt của bước 2 và bước 4 để chạy trong Claude Code nằm tại [srs-first-prompts.md](srs-first-prompts.md).

Bước 1 do script thực hiện. Bước 2–4 do AI thực hiện trực tiếp, không dùng script. Các thư mục output `docs/inputs/srs_raw/`, `gap_analysis/`, `feature_specs/`, `tasks/` được `init-project.py` tạo sẵn (rỗng).

**Bước 1 – Chuyển SRS sang Markdown (script).** Script [sync_srs.py](../../../platform/scripts/sync_srs.py) đọc file SRS `.xlsx` và tạo `docs/inputs/srs_raw/scr_<mã>_<slug>_raw.md` cho từng màn hình. Không dùng AI. File raw md là input bắt buộc của bước 2.

**Bước 2 – Phân tích màn hình (làm mịn raw md).** Luôn chạy. Input bắt buộc là file raw md của bước 1; thiếu file này thì dừng, vì SRS là nguồn chuẩn. Prototype là input tùy chọn, khai báo trong `delivery.srs_first.sources.prototype`. AI phân tích màn hình theo SRS. Nếu có prototype, AI đối chiếu thêm và lập bảng khớp/thiếu/thừa/khác nhau. Mẫu prompt: [srs-first-prompts.md](srs-first-prompts.md). Output:
- `docs/inputs/gap_analysis/scr_<mã>_<slug>_gap_analysis.md`, trạng thái `Draft`, gồm phân tích màn hình. Khi có prototype thì thêm bảng đối chiếu SRS–Prototype và danh sách Issue. Đặt tên theo file đầu vào của bước 1 (`scr_<mã>_<slug>_raw.md` → `scr_<mã>_<slug>_gap_analysis.md`).
- Danh sách câu hỏi/issue cần BA xác nhận, đưa vào [open questions](../../01-requirement-analysis/outputs/10-assumptions-constraints-risks/open-questions.xlsx) của Stage 01.

**Bước 3 – Lập Feature Specification.** Chuyển yêu cầu thành tài liệu kỹ thuật ngắn gọn, làm đầu vào cho Developer và AI. Nội dung: toàn bộ đặc tả full-stack của màn hình theo SRS (Database, API Contract, Business Rules, UI Components, ma trận phân quyền, Message, Acceptance Criteria). Đây là tài liệu gốc sạch nhất để AI đọc khi cần ngữ cảnh nghiệp vụ của màn hình.
- Input: output của bước 2, có hoặc không có prototype.
- Output: `docs/inputs/feature_specs/scr_<mã>_feature_spec.md`, trạng thái `Draft` hoặc `In Review`. Không ghi `Approved`.

**Bước 4 – Chia nhỏ Technical Tasks.** Input là Feature Specification của màn hình (output bước 3). Mẫu prompt: [srs-first-prompts.md](srs-first-prompts.md). Phân rã màn hình thành task theo bảy nhóm: Database, Backend/API, Business Logic, Frontend/UI, Permission, Integration, Testing. Nhóm không có nội dung trong feature spec thì không tạo task. Mỗi task ghi:
- Task ID, dạng `TASK-NNNN`. Số thứ tự duy nhất trong project theo [quy ước ID](../../standards/metadata/id-conventions.md), không đánh lại từ 0001 cho mỗi màn.
- Tên task, mục tiêu và phạm vi công việc.
- File/module dự kiến bị ảnh hưởng.
- Input/Dependency: trỏ đúng mục trong feature spec (ví dụ `scr_3.6_feature_spec.md`, mục API Contract), kèm task phụ thuộc nếu có.
- Phân loại: độc lập, phụ thuộc task nào, hoặc chạy song song được với task nào.
- Expected Output.
- Acceptance Criteria và Test Case đi kèm.
- Màn hình, mục yêu cầu SRS, phiên bản SRS và phiên bản prototype (nếu dùng), theo mục 4.

Quy tắc chung:
- Không thêm nghiệp vụ ngoài feature spec. Phần chưa rõ thì ghi câu hỏi mở và đánh dấu chờ ở task liên quan (mục 6), không tự điền.
- Ưu tiên tái sử dụng module và component có sẵn (base frontend, module backend hiện có). Chỉ tạo mới khi không có phương án phù hợp, và ghi rõ lý do.
- Không tạo task trùng giữa các màn: trước khi tạo, đọc các folder `scr_*_tasks/` đã có; công việc đã có thì tham chiếu task đó.
- Mỗi task khoảng 100k token; task lớn hơn thì tách tiếp.
- Task nhóm Integration có tác động thật tới hệ thống ngoài cần G2 trước khi thực thi (mục 10).

Output: một folder cho mỗi màn, `docs/inputs/tasks/scr_<mã>_tasks/` (ví dụ `scr_3.6_tasks/` cho màn 3.6). Trong folder là một file cho mỗi task, đặt tên `TASK-NNNN_<lớp>.md`, với `<lớp>` là một trong `database`, `api`, `frontend`, `business_logic`, `permission`, `integration`, `test`. Trạng thái `Draft` hoặc `In Review`, không ghi `Approved`. Tech Lead duyệt G3 song song theo mục 7. Theo [mẫu task breakdown](../../03-task-planning/templates/task-breakdown.md).

**Bước 5 – AI thực hiện từng task.** Mỗi lần giao một task có phạm vi, input và output rõ ràng. Không giao cả Feature trong một prompt. Prompt có thể chạy trên agent hoặc session khác nhau.

**Bước 6 – AI tự kiểm tra.** Chạy test, kiểm tra code, đối chiếu Acceptance Criteria trong feature spec và rà soát các trường hợp ngoại lệ.

**Bước 7 – Developer Review.** Developer kiểm tra nghiệp vụ, kiến trúc, bảo mật, chất lượng code và xác nhận hoàn thành. AI không tự xác nhận bước này.

**Khi không có prototype:**
- Bước 2 vẫn chạy để làm mịn raw md. Không có bảng đối chiếu, Issue từ đối chiếu hay điểm chỉ có trong prototype; mục 10 của output ghi "không có prototype, không đối chiếu".
- Bước 3 lấy input từ output bước 2, như khi có prototype.
- Không có cải tiến UX so với prototype (mục 5). Giao diện theo SRS và base frontend.
- Các quy tắc còn lại của chế độ (câu hỏi mở, gate, truy vết) vẫn áp dụng đầy đủ.

## 3. Nguồn sự thật khi code

| Khía cạnh | Nguồn chính | Khi nguồn chính thiếu hoặc mâu thuẫn |
|---|---|---|
| Yêu cầu: chức năng, business rule, luồng nghiệp vụ, thao tác, validation, thông báo | SRS (nguồn chuẩn duy nhất) | Ghi câu hỏi mở và đánh dấu chờ trong code. Không suy từ prototype để điền. |
| Bố cục và cách hiển thị màn hình | Prototype (tham chiếu giao diện, nếu có) | Không có prototype: theo SRS và base frontend. Prototype mâu thuẫn SRS thì theo SRS và ghi khác biệt. |
| Component, style, theme | Base frontend (`sources.ui_base`): component, pattern và convention có sẵn | Dùng component gần nhất trong base; không tự tạo design system mới. Ghi khác biệt so với prototype. |
| Hợp đồng API, dữ liệu | Đề xuất trong hồ sơ G2 (Draft) | FE gọi mock theo hợp đồng đề xuất; hợp đồng chính thức chốt ở G2. |

Prototype chỉ là tham chiếu giao diện, không phải nguồn yêu cầu và không phải code để chép. Không lấy business rule hay thao tác từ prototype; phần prototype thể hiện mà SRS chưa có thì ghi thành câu hỏi mở. Giá trị mẫu trong SRS hoặc prototype không dùng làm giá trị mặc định hay dữ liệu chuẩn.

## 4. Chia công việc theo màn hình nghiệp vụ

1. Lát cắt công việc là một **màn hình nghiệp vụ** được liệt kê trong SRS. Màn hình chỉ có trong prototype không tự thành lát cắt; ghi thành câu hỏi mở.
2. Mỗi màn hình được phân rã tiếp thành task theo [mẫu task breakdown](../../03-task-planning/templates/task-breakdown.md): chia thành deliverable có thể kiểm chứng, gồm phát triển, tích hợp, test và tài liệu.
3. Mỗi task ghi màn hình, mục yêu cầu trong SRS, phiên bản SRS và phiên bản prototype (nếu dùng).

## 5. Cải tiến trải nghiệm người dùng

Khi giao diện trong prototype có thể làm tốt hơn (ít bước hơn, phản hồi rõ hơn, tránh mất dữ liệu, dễ tiếp cận hơn, nhất quán với base frontend), AI đề xuất cải tiến và ghi vào implementation summary, mục "Đề xuất cải tiến UX".

| `ux_improvements` | Cách xử lý |
|---|---|
| `apply_and_record` (mặc định) | Áp dụng cải tiến không đổi nghiệp vụ, ghi lại và đưa vào hồ sơ G1 để PO xác nhận. PO từ chối thì hoàn về theo prototype. |
| `propose_only` | Code đúng prototype; cải tiến chỉ ghi dạng đề xuất. |

Cải tiến làm đổi business rule, quyền, dữ liệu hoặc kết quả nghiệp vụ luôn là câu hỏi mở cho PO, không tự áp dụng.

## 6. Xác nhận bổ sung trong lúc phát triển

Phát sinh trong lúc code được ghi vào artifact chuẩn của giai đoạn tương ứng, không lập sổ riêng:

| Loại thông tin | Ghi vào | Ai xác nhận |
|---|---|---|
| Câu hỏi nghiệp vụ, thiếu hoặc mâu thuẫn trong SRS (kể cả so với prototype) | [Open questions](../../01-requirement-analysis/outputs/10-assumptions-constraints-risks/open-questions.xlsx) của Stage 01, kèm nhóm và mức quyết định | Theo nhóm A–D trong sổ |
| Giả định để code tiếp | Sổ giả định, ràng buộc, rủi ro của Stage 01 | BA / PO |
| Quyết định kỹ thuật, hợp đồng API | ADR hoặc tài liệu thiết kế của Stage 02 | Tech Lead / Solution Architect |
| Câu trả lời đã có | Cập nhật hồ sơ của giai đoạn đó (Draft), rồi cập nhật code | Người được hỏi |

Mỗi câu trả lời cập nhật vào hồ sơ là một thay đổi của bản trình duyệt; không chỉ sửa code.

Khi còn câu hỏi mở: làm phần giao diện và đánh dấu chờ ở chỗ liên quan (ví dụ `TODO(OQ-0012)`), không tự điền logic nghiệp vụ. Phần đã rõ thì code bình thường.

## 7. Gate trong chế độ này

Gate không bị bỏ. Chỉ thời điểm chặn thay đổi:

| Gate | Chế độ `srs_first` |
|---|---|
| G1, G2, G3 có trong `deferred_gates` | Không chặn bắt đầu hoặc tiếp tục coding. Hồ sơ vẫn lập theo template của từng stage, trạng thái `Draft` / `In Review`, và trình duyệt song song. Code coi hồ sơ đang trình là **baseline tạm** để triển khai. |
| G1, G2, G3 không có trong `deferred_gates` | Chặn như `standard`. |
| G4 | Chặn merge như `standard`. Với `merge_policy: after_deferred_gates`, thêm điều kiện các gate trong `deferred_gates` phải `Approved` cho phần thay đổi trước khi merge vào nhánh tích hợp. |
| G5 | Trước khi trình G5, G1/G2/G3 phải `Approved` cho đúng phạm vi phát hành và code phải khớp phiên bản đã duyệt. Không ngoại lệ trong chế độ này. |
| G6, G7 | Không đổi. |

Baseline yêu cầu là SRS. Prototype không thuộc baseline duyệt.

Ràng buộc với AI giữ nguyên: AI không ghi `Approved`, không ghi quyết định gate, không đổi "baseline tạm" thành baseline đã duyệt. "Triển khai như đã duyệt" nghĩa là code tiếp tục theo bản đang trình, không phải bản đó được duyệt.

## 8. Khi gate duyệt có thay đổi

- Gate `approved`: đối chiếu phiên bản được duyệt với phiên bản code đã dùng. Có khác biệt thì cập nhật code và ghi trong implementation summary.
- Gate `changes_requested` hoặc `rejected`: cập nhật hồ sơ, sửa code theo; phần đã merge cần sửa thì mở PR mới qua G4. Chi phí làm lại đã được chấp nhận khi bật chế độ.
- Thay đổi sau approval vẫn theo quy tắc [gate policy](../human-review-gates/gate-policy.md#quy-tắc): approval chỉ có hiệu lực với đúng phiên bản.

## 9. Truy vết

Mỗi task ghi trong [implementation summary](../../04-development/outputs/implementation-summary-template.md):

- Chế độ `srs_first`, `decision_ref`, phiên bản SRS, phiên bản prototype (nếu dùng) và commit base frontend đã dùng.
- Màn hình nghiệp vụ và mục yêu cầu SRS của task.
- Trạng thái G1/G2/G3 tại thời điểm code (ví dụ `G2: In Review v0.3`).
- Câu hỏi mở và giả định đang chờ, cải tiến UX đã áp dụng hoặc đề xuất.

## 10. Giới hạn

- Không áp dụng cho thay đổi bảo mật trọng yếu, migration dữ liệu thật hoặc tích hợp hệ thống ngoài có tác động thật; các việc này vẫn cần G2 trước khi thực thi.
- Không cấp quyền mới cho AI. Mức autonomy theo [chính sách mức tự chủ](../ai-governance/ai-autonomy-levels.md).
- Platform local (`workflow_engine`) chưa hỗ trợ chế độ này và vẫn chạy thứ tự stage của `standard`; chế độ hiện được áp dụng ở mức quy trình và tài liệu.
