{{- define "redfish-controller.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "redfish-controller.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "redfish-controller.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "redfish-controller.labels" -}}
app.kubernetes.io/name: {{ include "redfish-controller.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "redfish-controller.databaseUrl" -}}
{{- if .Values.database.internal.enabled -}}
postgresql+asyncpg://redfish:{{ .Values.secrets.databasePassword }}@{{ include "redfish-controller.fullname" . }}-timescaledb:5432/redfish
{{- else -}}
postgresql+asyncpg://{{ .Values.database.external.username }}:{{ .Values.secrets.databasePassword }}@{{ .Values.database.external.host }}:{{ .Values.database.external.port }}/{{ .Values.database.external.database }}
{{- end -}}
{{- end -}}

{{- define "redfish-controller.redisUrl" -}}
{{- if .Values.redis.internal.enabled -}}
redis://{{ include "redfish-controller.fullname" . }}-redis:6379/0
{{- else -}}
{{ .Values.redis.external.url }}
{{- end -}}
{{- end -}}
