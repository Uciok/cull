"""Safety rules for the rendered k3s manifests (stdin: `helm template` output).

- no volume or mount points at /export (export is a compose feature, ADR 0012);
- every hostPath volume is mounted readOnly in every container that mounts it;
- every container that gets CULL_* settings has CULL_EXPORT_ENABLED="false".
"""

import sys

import yaml

errors: list[str] = []
for doc in yaml.safe_load_all(sys.stdin):
    if not doc or doc.get("kind") not in {"Deployment", "StatefulSet", "Job"}:
        continue
    name = f"{doc['kind']}/{doc['metadata']['name']}"
    pod = doc["spec"]["template"]["spec"]
    host_paths = {v["name"] for v in pod.get("volumes", []) if "hostPath" in v}
    for v in pod.get("volumes", []):
        if "export" in str(v.get("hostPath", {}).get("path", "")):
            errors.append(f"{name}: hostPath volume {v['name']} points at an export folder")
    for c in pod.get("containers", []):
        for m in c.get("volumeMounts", []):
            if m["mountPath"].startswith("/export"):
                errors.append(f"{name}/{c['name']}: mounts {m['mountPath']}")
            if m["name"] in host_paths and m.get("readOnly") is not True:
                errors.append(f"{name}/{c['name']}: hostPath {m['name']} is not readOnly")
        env = {e["name"]: e.get("value") for e in c.get("env", [])}
        if any(k.startswith("CULL_") for k in env) and env.get("CULL_EXPORT_ENABLED") != "false":
            errors.append(f"{name}/{c['name']}: CULL_EXPORT_ENABLED must be \"false\"")

for e in errors:
    print(f"FAIL {e}")
print("render rules: ok" if not errors else f"render rules: {len(errors)} failure(s)")
sys.exit(1 if errors else 0)
