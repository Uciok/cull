{{/* Environment shared by migrate, api and worker: the same CULL_* as compose. */}}
{{- define "cull.env" -}}
- name: POSTGRES_PASSWORD
  valueFrom:
    secretKeyRef: { name: {{ .Values.postgres.passwordSecret }}, key: password }
- name: CULL_DATABASE_URL
  value: "postgresql+psycopg://{{ .Values.postgres.user }}:$(POSTGRES_PASSWORD)@postgres:5432/{{ .Values.postgres.db }}"
- name: CULL_REDIS_URL
  value: redis://redis:6379/0
- name: CULL_S3_ENDPOINT
  value: http://seaweedfs:8333
- name: CULL_S3_BUCKET
  value: cull
- name: CULL_STUCK_AFTER_MINUTES
  value: {{ .Values.stuckAfterMinutes | quote }}
# Photos are read-only everywhere in the cluster (ADR 0012): no XMP export here.
- name: CULL_EXPORT_ENABLED
  value: "false"
{{- end -}}

{{- define "cull.photos" -}}
- name: photos
  hostPath: { path: {{ .Values.photosHostPath }}, type: Directory }
{{- end -}}
