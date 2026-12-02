# Scripts

## Scripts

| Script | Trách nhiệm |
|---|---|
| `init-project.py` | Tạo Project Instance mới. Tham số: `--name`, `--slug` (bắt buộc), `--tools` (mặc định `claude`), `--no-project-management`. |
| `validate-project.py` | Kiểm tra cấu trúc và cấu hình dự án. Tham số: `--project` (bắt buộc), `--framework`. |
| `sync-framework.py` | Cập nhật template và tài nguyên theo phiên bản Framework mới, không ghi đè tài liệu dự án đã phát sinh. Tham số: `--framework`, `--project` (bắt buộc), `--apply`, `--overwrite`. |
| `build-guide.py` | Nhúng `framework/guide/guide-data.yml` vào `framework/guide/index.html`. Tham số: `--check` để kiểm tra index đã cập nhật chưa. |
| `guide-server.py` | Chạy server local, chỉ đọc, phục vụ guide và tiến độ dự án. Tham số: `--port` (mặc định `8765`), `--state-dir`. |
| `resolve-context.py` | Xem rule, skill, reference và route dự kiến cho một Story/repo/revision. Chỉ đọc; không gọi model, không cấp quyền hoặc ghi gate. Xem [hướng dẫn cấu hình và chạy](../docs/context-resolution.md). |
| `ai-budget.py` | Ghi hạn mức và chi phí theo Story/Feature, đối soát usage và xuất báo cáo JSON/CSV. Không gọi provider. Xem [hướng dẫn ngân sách](../docs/ai-budget.md). |
| `sync_srs.py` | Chuyển file SRS `.xlsx` duy nhất trong `docs/inputs/` thành mỗi sheet một file `.md` trong `docs/inputs/srs_raw/`. Chỉ đọc và báo cáo file prototype `.html` nếu có. Tham số: `project_dir` (bắt buộc). Xem mục [Đồng bộ SRS](#đồng-bộ-srs). |
| `gap_analysis.py` | Bước 2 của chế độ `srs_first`: đối chiếu từng màn trong `srs_raw/` với prototype `.html` đã khai báo, ghi `docs/inputs/gap_analysis/`. Tham số: `project_dir` (bắt buộc). Không khai báo prototype thì bỏ qua. Xem mục [Đối chiếu prototype](#đối-chiếu-prototype). |
| `feature_spec.py` | Bước 3 của chế độ `srs_first`: ghép feature spec `Draft` cho một màn từ `srs_raw/`, ghi `docs/feature_specs/scr_<mã>_feature_spec.md`. Tham số: `project_dir`, `--screen` (bắt buộc), `--force`. Xem mục [Lập feature spec](#lập-feature-spec). |

> **Nguyên tắc:** `init-project.py` không sinh source code Backend/Frontend. Các repository code được tạo riêng theo công nghệ và quy trình khởi tạo tương ứng. Script này chỉ chịu trách nhiệm tạo workspace, cấu trúc tài liệu và cấu hình AI-Driven SDLC.

## Phân biệt tài nguyên AI

| Vị trí | Phạm vi | Ghi chú |
|---|---|---|
| `rules/`, `skills/` (trong Project Instance) | Riêng của từng dự án | Có thể bổ sung hoặc tùy chỉnh. |
| `shared-ai/rules/`, `shared-ai/skills/` | Dùng chung giữa các dự án | Quản lý tập trung tại một nơi. |
| `.ai-sdlc/project.yaml` | Riêng của từng dự án | Manifest chính thức: `project.id`, `project.name`, framework version, technology stack, tài nguyên AI và autonomy. Xem [manifest mẫu](../config-examples/project.yaml). |

Đường dẫn `ai.local_resources.rules_path` và `skills_path` tính từ gốc project. Init trỏ hai trường này tới thư mục của công cụ đầu tiên trong `--tools`. Validator kiểm tra cả hai thư mục được khai báo và [approval policy](../approval-engine/README.md) nếu có. Project mới có thể báo `STACK_UNDEFINED` cho đến khi điền technology stack.

**Project được tạo bằng bản cũ:** sao lưu cấu hình, chuyển `config.yml` sang `.ai-sdlc/project.yaml` và đổi `project.slug` thành `project.id`. Giữ các đường dẫn local hiện có vì chúng vẫn tính từ gốc project. Chạy validator để kiểm tra trước khi bỏ file cũ. Init không sửa hoặc ghi đè project đã có.

## Cách chạy script

Từ gốc repo, cài platform và các dependency (Python 3.10+) trước khi chạy:

```bash
python3 -m pip install -e ./platform
```

### Trường hợp 1: Tạo Project Instance sử dụng Claude Code

```bash
python3 platform/scripts/init-project.py \
  --name "Project CRM" \
  --slug "Project-CRM"
```

### Trường hợp 2: Sử dụng Claude Code và Cursor

```bash
python3 platform/scripts/init-project.py \
  --name "Project CRM" \
  --slug "Project-CRM" \
  --tools claude,cursor
```

### Trường hợp 3: Sử dụng GitHub Copilot

```bash
python3 platform/scripts/init-project.py \
  --name "Project ERP" \
  --slug "Project-ERP" \
  --tools copilot
```

### Trường hợp 4: Không tạo Project Management

```bash
python3 platform/scripts/init-project.py \
  --name "Project CRM" \
  --slug "Project-CRM" \
  --tools claude \
  --no-project-management
```

## Hồ sơ Project Management

Mặc định, init tạo charter `Draft`, hướng dẫn và các register `No entries` trong `docs/project-management/`. Dùng `_templates/` cho hồ sơ chi tiết, báo cáo trạng thái và closeout. `.ai-sdlc/project.yaml` là nguồn cấu hình platform; phạm vi, KPI, baseline và thẩm quyền thuộc charter đã duyệt. `--no-project-management` bỏ qua toàn bộ phần này. Xem [Project Management](../../framework/project-management/README.md).

## Đồng bộ SRS

`sync_srs.py` đọc `<project>/docs/inputs/`, không ghi gì ngoài `docs/inputs/srs_raw/`. Script dùng `openpyxl` và `Pillow`, đã khai báo trong `platform/requirements.txt`; cài theo hướng dẫn ở [Cách chạy script](#cách-chạy-script).

```bash
python3 platform/scripts/sync_srs.py projects/<project-id>
```

Quy tắc đầu vào:

- `docs/inputs/` phải có đúng một file `.xlsx`. Thiếu hoặc có nhiều file thì script báo lỗi và thoát với mã `1`.
- Tối đa một file `.html` prototype. Script đọc nguyên file và báo số ký tự, không tạo output theo màn.
- File tạm `~$*` và `.~lock*` bị bỏ qua.

Quy tắc đặt tên file `.md`, theo sheet:

| Sheet | Tên file |
|---|---|
| Bắt đầu bằng `<số>.<số> <tên>`, ví dụ `3.6 Học phí niên chế` | `scr_3.6_hoc_phi_nien_che_raw.md` |
| Tên chứa `danh mục`, `nguồn dữ liệu` hoặc `dữ liệu` | `ref_<slug>_raw.md` |
| Sheet khác | `00_<slug>_raw.md` |

`slug` là tên không dấu, chữ thường, các ký tự khác thay bằng `_`. Phần trong ngoặc đơn của tên sheet bị bỏ.

Ảnh trong sheet màn hình (`<số>.<số> <tên>`):

- Mọi ảnh nằm trong sheet, gồm ảnh của mục `3. Layout màn hình` và ảnh khác, được lưu vào `docs/inputs/srs_raw/assets/<mã màn>/dong<N>_<thứ tự>.<png|jpg|gif>`. Thứ tự đánh số theo dòng rồi theo cột, bắt đầu từ 1 cho mỗi dòng.
- Trong file `scr_<mã>_*_raw.md`, mỗi ảnh được thêm thành `![Ảnh dòng N](assets/<mã màn>/...)` ngay sau dòng `## Dòng N` mà ảnh neo vào. Đường dẫn tương đối với `srs_raw/`.
- Ảnh trong sheet không phải màn hình bị bỏ qua và in cảnh báo ra stderr.
- Ảnh có toạ độ tuyệt đối (không neo vào ô) không xác định được dòng nên bị bỏ qua và in cảnh báo.
- Ảnh định dạng khác `png`, `gif`, `jpeg` được lưu dưới dạng `png`.
- Hai sheet cùng mã màn mà đều có ảnh thì script báo lỗi, vì thư mục `assets/<mã màn>/` sẽ bị trộn.
- Thiếu Pillow trong khi SRS có ảnh thì script báo lỗi và không ghi file nào.

Hành vi khi ghi:

- Mọi sheet và ảnh được đọc vào bộ nhớ trước. Nếu workbook lỗi, script không ghi file nào.
- Hai sheet cùng sinh một tên file thì script báo lỗi; đổi tên một trong hai sheet rồi chạy lại.
- File trùng tên được ghi đè và in `[OVERWRITE]`. File `srs_raw/` của sheet hoặc ảnh đã xóa không bị xóa; hãy xóa tay nếu cần, kể cả thư mục `assets/<mã màn>/` cũ.
- Mỗi file có dòng comment nguồn, tiêu đề là tên sheet, và mỗi dòng có dữ liệu thành mục `## Dòng N` với các ô dạng `- [Cột] giá trị`.

File trong `srs_raw/` là output sinh tự động: không sửa tay. Muốn thay đổi nội dung, sửa file SRS gốc rồi chạy lại script.

Mã thoát: `0` khi thành công, `1` khi có lỗi (thông báo in ra stderr với tiền tố `error:`). Script không phê duyệt, không đánh dấu gate và không ghi quyết định.

## Đối chiếu prototype

`gap_analysis.py` thực hiện Bước 2 của [chế độ srs_first](../../framework/governance/delivery-modes/srs-first.md). Bước này chỉ chạy khi `.ai-sdlc/project.yaml` khai báo `delivery.srs_first.sources.prototype`. Không khai báo thì script in `[SKIP]` và thoát với mã `0`, không ghi gì.

```bash
python3 platform/scripts/gap_analysis.py projects/<project-id>
```

- Đọc `.ai-sdlc/project.yaml` và kiểm tra bằng `validate_delivery` của platform. Chạy [sync_srs.py](#đồng-bộ-srs) trước để có `docs/inputs/srs_raw/`.
- Ghi `docs/inputs/gap_analysis/scr_<mã>_<slug>_gap_analysis.md` cho mỗi màn có trong cả SRS và prototype, cùng `00_tong_hop_gap_analysis.md` (bảng đối chiếu và danh sách câu hỏi).
- So khớp nhãn giao diện theo chuỗi, không phân biệt hoa thường. Nhãn trong bảng dữ liệu mẫu và hằng số dùng chung không được tính. Tên sheet bị Excel cắt 31 ký tự được so khớp theo tiền tố.
- Nhãn có trong prototype mà SRS không nhắc (**thừa**) thành câu hỏi đề xuất. Nhãn SRS nêu mà prototype không thấy (**thiếu**) chỉ ghi chú, không thành câu hỏi. Màn chỉ có trong prototype thành câu hỏi, không thành lát cắt. Kết quả là gợi ý để rà soát, không phải kết luận.
- Các file có dòng marker `sinh bởi platform/scripts/gap_analysis.py` được ghi đè khi chạy lại. Nếu gặp file cùng tên không có marker (có thể đã sửa tay), script báo lỗi và không ghi file nào.
- Không ghi `open-questions.xlsx`, không gán OQ-ID, không ghi trạng thái duyệt hay quyết định gate. Câu hỏi cần BA rà soát rồi mới đưa vào sổ.
- Prototype được đọc theo cấu trúc của prototype v7 (`def('<mã>', ...)`). Nếu không tìm thấy khai báo màn nào thì script báo lỗi; cấu trúc lệch một phần thì kết quả có thể thiếu. Script không chạy JavaScript của prototype.
- Mã thoát: `0` khi thành công hoặc bỏ qua, `1` khi có lỗi (thông báo in ra stderr với tiền tố `error:`).

## Lập feature spec

`feature_spec.py` thực hiện Bước 3 của [chế độ srs_first](../../framework/governance/delivery-modes/srs-first.md). Chỉ chạy khi `.ai-sdlc/project.yaml` có `delivery.mode: srs_first`, `delivery.decision_ref` và `delivery.srs_first.sources.srs`.

```bash
python3 platform/scripts/feature_spec.py projects/<project-id> --screen 3.6
```

- Đọc `docs/inputs/srs_raw/scr_<mã>_*_raw.md`. Chạy [sync_srs.py](#đồng-bộ-srs) trước.
- Nếu project khai báo prototype, đọc output Bước 2 `docs/inputs/gap_analysis/scr_<mã>_*gap_analysis.md`. Thiếu file thì báo lỗi.
- Ghi `docs/feature_specs/scr_<mã>_feature_spec.md`, trạng thái `Draft`. Không ghi đè file đã có nếu thiếu `--force`, vì file có thể đã được sửa tay.
- Các mục lấy nguyên văn từ SRS, kèm cột gốc (ví dụ `- [B] …`). Các mục SRS không định nghĩa (API Contract, Acceptance Criteria, câu hỏi mở) là `TODO(AI)` để người viết hoặc AI điền.
- Không gọi model, không ghi `Approved`, không ghi quyết định gate.

## Outputs của QA, Deployment và Monitoring

Khi khởi tạo, ba stage dưới đây có thư mục `outputs/` chứa README hướng dẫn và các file `*-example.md` từ framework. File ví dụ không phải kết quả kiểm thử, phê duyệt hay bằng chứng vận hành. Thư mục con thực tế chỉ được tạo khi có đợt kiểm thử, triển khai hoặc vận hành tương ứng:

| Stage | Đường dẫn lưu hồ sơ thực tế |
|---|---|
| `06-testing-qa` | `docs/06-testing-qa/outputs/<project>/<release-or-cycle>/` |
| `07-deployment` | `docs/07-deployment/outputs/<project>/<release-ID>/` |
| `08-monitoring-maintenance` | `docs/08-monitoring-maintenance/outputs/<service>/<env>/<period-or-incident-id>/` |

## Kiểm tra và đồng bộ

Từ gốc repo, sau khi tạo Project CRM:

```bash
python3 platform/scripts/validate-project.py --project projects/Project-CRM --framework framework
python3 platform/scripts/sync-framework.py --framework framework --project projects/Project-CRM
```

### Chế độ đồng bộ

| Chế độ | Hành vi |
|---|---|
| Dry run (mặc định) | Liệt kê file dự kiến chép, bỏ qua hoặc conflict; không ghi tài nguyên, manifest hay nhật ký. |
| `--apply` | Ghi thay đổi vào `.ai-sdlc/framework-resources/` và cập nhật manifest. Không cập nhật các bản template theo stage đã được init chép vào `docs/`. |
| `--overwrite` | Cho phép thay file đích khác nội dung, kể cả file chưa được quản lý. Dùng riêng để xem trước; chỉ ghi khi kèm `--apply`. Không bỏ qua file chỉ đọc hoặc mục recovery chưa xác minh được. |

**Cập nhật mẫu cho dự án cũ:** Tra [danh mục mẫu chuẩn](../../framework/templates/README.md) trong repo framework. Khi cần dùng mẫu mới, đối chiếu bản chuẩn với bản tại `docs/<stage>/_templates/`, rồi cập nhật thủ công phần mẫu chưa điền và giữ tùy chỉnh cần thiết. Không sửa hồ sơ đã điền hoặc baseline đã duyệt. Các file chỉ dẫn trong `.ai-sdlc/framework-resources/templates/` không phải bản mẫu để điền.

### Checksum và xử lý conflict

- `.ai-sdlc/framework-sync.json` lưu SHA-256 của tài nguyên do sync quản lý. Nếu file đích khác nguồn và đã khác checksum mốc, sync mặc định giữ nguyên file và checksum mốc, đồng thời báo conflict (exit code `2`). File khác nội dung chưa được quản lý được bỏ qua. Hãy đối chiếu, sao lưu thay đổi cần giữ và xem dry run trước khi quyết định dùng `--apply --overwrite`.
- Nếu bản sync cũ đã ghi sai checksum mốc, bản mới không tự suy đoán nội dung từng được cài; hãy đối chiếu file với nguồn trước khi xử lý conflict và chạy lại.
- Sync kiểm tra lại đích trước khi thay file, nhưng kiểm tra checksum và thay file không phải một thao tác nguyên tử chung. Không chạy sync đồng thời với trình sửa file hoặc lần sync khác.

### Quyền file và thư mục staging

- Sync giữ quyền truy cập của manifest và tài nguyên đích đã có; tài nguyên mới lấy quyền từ nguồn, còn manifest mới có quyền `0600` trên POSIX. Trên Linux, sync giữ POSIX access ACL và chủ sở hữu/nhóm của đích đã có; manifest mới không kế thừa access ACL. Nếu không thể giữ quyền cần thiết, sync báo conflict và không thay file. Quản trị quyền sở hữu và nhóm ở thư mục cha của workspace dùng chung.
- Sync đặt file tạm trong thư mục staging riêng cùng filesystem. File tài nguyên giữ timestamp và các thuộc tính `user.*` của nguồn nếu được hỗ trợ, nhưng không nhập quyền nguồn vào file đích đã có. Trên Windows, kiểm tra quyền dựa vào cờ read-only và ACL của staging phụ thuộc cấu hình máy.

### Khôi phục lần sync bị gián đoạn

- Trước khi thay tài nguyên, sync chuẩn bị manifest và kiểm tra quyền. Mỗi thay đổi được ghi trước vào `.ai-sdlc/framework-sync.pending.json`; nhật ký giữ quyền của manifest hoặc dùng quyền riêng khi chưa có manifest. Trên POSIX, sync flush các thư mục chứa file đổi tên và các thư mục mới tạo.
- Nếu bị gián đoạn hoặc không ghi được manifest cuối, giữ nguyên nhật ký và `.ai-sdlc/framework-sync.proofs/`, rồi chạy lại. Sync chỉ cập nhật checksum mốc khi inode của file đích trùng liên kết cứng proof và cả checksum nội dung lẫn mốc cũ đều khớp. Nếu filesystem không hỗ trợ liên kết cứng giữa staging và `.ai-sdlc/`, sync không thay tài nguyên.
- Mục không xác minh được vẫn nằm trong nhật ký và được báo conflict. Nếu không đọc được nhật ký, dùng tài khoản đã chạy sync hoặc khôi phục quyền nhóm bảo trì. Nếu nhật ký không hợp lệ hoặc thiếu proof, đối chiếu thủ công trước khi dọn nhật ký và chạy lại.

## AI-Driven SDLC Platform

Các script init/validate/sync không thực hiện phê duyệt hoặc cấp quyền merge/deploy. Xem [Platform README](../README.md) để biết phạm vi hiện có và [Architecture](../docs/architecture.md) trước khi nối platform với hệ thống bên ngoài.

## Guide theo vai trò, giai đoạn và dự án

```bash
python3 platform/scripts/build-guide.py          # nhúng framework/guide/guide-data.yml vào index.html (--check để kiểm tra)
python3 platform/scripts/guide-server.py         # http://127.0.0.1:8765/framework/guide/index.html, thêm --port và --state-dir nếu cần
```

- Tab **Theo vai trò** và **Theo giai đoạn** chỉ cần mở `framework/guide/index.html`. Dữ liệu khung nằm ở `framework/guide/guide-data.yml`; sửa file này rồi chạy `build-guide.py`.
- Link trong guide mở tài liệu `.md` dưới dạng trang đã render (bảng, danh sách, code block) khi xem qua `guide-server.py`; mở `index.html` trực tiếp bằng `file://` thì link hiện Markdown thô. Server chỉ phục vụ `framework/` và `shared-ai/`, và hiển thị HTML nhúng trong Markdown như văn bản.
- Tab **Theo dự án** cần `guide-server.py`. Mỗi lần chọn dự án, server đọc ngay trạng thái hiện tại. Server chỉ nghe ở `127.0.0.1`, chỉ có API đọc, và không ghi vào dự án hay governance store.
- Trạng thái workflow và gate lấy từ SQLite của Workflow Engine tại `--state-dir` (mặc định `~/.ai-sdlc/state`), cùng thư mục mà service ghi phê duyệt dùng. Đầu ra bắt buộc được xác định bằng việc file trong `docs/<giai-đoạn>/` có tồn tại và đã khác bản template gốc. Chưa có execution trong store thì dự án hiện là "chưa bắt đầu workflow".
