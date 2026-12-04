# mail-service

Shared transactional email service for mmlabs apps. A caller sends a mail **type**
(e.g. `SIMAP_DEVICE_ASSIGN`), a recipient and data; the service renders the template and sends it
through Gmail.

Status: design phase. Spec, plan and usage: [docs/spec-v1.md](docs/spec-v1.md).
