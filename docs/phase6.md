# Phase 6 checkpoint log

## A · Deployment boundaries

Audited all tracked Phase 5 files and the reference tree at bef5ec8. Original suites passed (90 offline plus three private). The original Docker desk ran historical training, the primary backup missed liquid and research state, and the two secondary services lacked health checks. The cloud desk now runs reporting only. Dedicated host timer snapshots three locked databases via SQLite online backup, validates integrity, includes history and reports and keeps three sets. Recovery checks hashes before changing files and retains a rollback copy. Secure controls and passwords stay outside backups. The CI script uses a disposable public GitHub runner and ephemeral secrets. Only the operator's actual tailnet can verify private connectivity.
