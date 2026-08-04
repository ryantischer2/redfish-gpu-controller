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

{{- define "redfish-controller.serviceAccountName" -}}
{{- if .Values.serviceAccount.name -}}
{{ .Values.serviceAccount.name }}
{{- else -}}
{{ include "redfish-controller.fullname" . }}
{{- end -}}
{{- end -}}

{{- define "redfish-controller.databaseHost" -}}
{{- if .Values.database.internal.enabled -}}
{{ include "redfish-controller.fullname" . }}-timescaledb
{{- else -}}
{{ .Values.database.external.host }}
{{- end -}}
{{- end -}}

{{- define "redfish-controller.databaseName" -}}
{{- if .Values.database.internal.enabled -}}redfish{{- else -}}{{ .Values.database.external.database }}{{- end -}}
{{- end -}}

{{- define "redfish-controller.databaseUsername" -}}
{{- if .Values.database.internal.enabled -}}redfish{{- else -}}{{ .Values.database.external.username }}{{- end -}}
{{- end -}}

{{- define "redfish-controller.databasePasswordSecretName" -}}
{{- if and (not .Values.database.internal.enabled) .Values.database.external.passwordSecretName -}}
{{ .Values.database.external.passwordSecretName }}
{{- else -}}
{{ include "redfish-controller.fullname" . }}-secrets
{{- end -}}
{{- end -}}

{{- define "redfish-controller.databasePasswordSecretKey" -}}
{{- if and (not .Values.database.internal.enabled) .Values.database.external.passwordSecretName -}}
{{ .Values.database.external.passwordSecretKey }}
{{- else -}}
DATABASE_PASSWORD
{{- end -}}
{{- end -}}

{{- define "redfish-controller.databaseUrl" -}}
postgresql+asyncpg://{{ include "redfish-controller.databaseUsername" . }}:$(DATABASE_PASSWORD)@{{ include "redfish-controller.databaseHost" . }}:{{ ternary 5432 .Values.database.external.port .Values.database.internal.enabled }}/{{ include "redfish-controller.databaseName" . }}
{{- end -}}

{{- define "redfish-controller.databaseEnv" -}}
- name: DATABASE_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ include "redfish-controller.databasePasswordSecretName" . | quote }}
      key: {{ include "redfish-controller.databasePasswordSecretKey" . | quote }}
- name: DATABASE_URL
  value: {{ include "redfish-controller.databaseUrl" . | quote }}
{{- end -}}

{{- define "redfish-controller.secretEnv.jwt" -}}
- name: JWT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "redfish-controller.fullname" . }}-secrets
      key: JWT_SECRET
{{- end -}}

{{- define "redfish-controller.secretEnv.credentials" -}}
- name: CREDENTIAL_MASTER_KEY
  valueFrom:
    secretKeyRef:
      name: {{ include "redfish-controller.fullname" . }}-secrets
      key: CREDENTIAL_MASTER_KEY
{{- end -}}

{{- define "redfish-controller.secretEnv.platformAdmin" -}}
- name: PLATFORM_ADMIN_TOKEN
  valueFrom:
    secretKeyRef:
      name: {{ include "redfish-controller.fullname" . }}-secrets
      key: PLATFORM_ADMIN_TOKEN
      optional: true
{{- end -}}

{{- define "redfish-controller.secretEnv.redis" -}}
- name: REDIS_URL
  valueFrom:
    secretKeyRef:
      name: {{ include "redfish-controller.fullname" . }}-secrets
      key: REDIS_URL
{{- end -}}

{{- define "redfish-controller.secretEnv.eventIngest" -}}
{{- if .Values.config.eventIngestSecret }}
- name: EVENT_INGEST_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "redfish-controller.fullname" . }}-secrets
      key: EVENT_INGEST_SECRET
{{- end }}
{{- end -}}

{{- define "redfish-controller.redisProbeCommand" -}}
python - <<'PY'
import os
import redis

client = redis.Redis.from_url(
    os.environ["REDIS_URL"],
    socket_connect_timeout=2,
    socket_timeout=2,
)
try:
    client.ping()
finally:
    client.close()
PY
{{- end -}}

{{- define "redfish-controller.redisUrl" -}}
{{- if .Values.redis.internal.enabled -}}
{{- if .Values.secrets.redisPassword -}}
redis://:{{ .Values.secrets.redisPassword }}@{{ include "redfish-controller.fullname" . }}-redis:6379/0
{{- else -}}
redis://{{ include "redfish-controller.fullname" . }}-redis:6379/0
{{- end -}}
{{- else -}}
{{ .Values.redis.external.url }}
{{- end -}}
{{- end -}}

{{- define "redfish-controller.validate" -}}
{{- if eq .Values.config.environment "production" -}}
{{- $weakJwt := list "" "change-me" "change-me-in-production" -}}
{{- $weakCredential := list "" "change-me" "change-me-with-32-plus-random-chars" "dev-only-unsafe-master-key-change-me" -}}
{{- $requiredValues := dict
  "api.image" .Values.api.image
  "frontend.image" .Values.frontend.image
  "worker.image" .Values.worker.image
  "scheduler.image" .Values.scheduler.image
  "secrets.jwtSecret" .Values.secrets.jwtSecret
  "secrets.credentialMasterKey" .Values.secrets.credentialMasterKey
  "secrets.platformAdminToken" .Values.secrets.platformAdminToken
  "secrets.databasePassword" .Values.secrets.databasePassword
  "secrets.redisPassword" .Values.secrets.redisPassword
  "config.eventIngestSecret" .Values.config.eventIngestSecret
-}}
{{- range $name, $value := $requiredValues -}}
{{- if hasPrefix "REPLACE_WITH" (toString $value) -}}
{{- fail (printf "production requires replacing placeholder %s" $name) -}}
{{- end -}}
{{- end -}}
{{- if and .Values.simulator.enabled (hasPrefix "REPLACE_WITH" (toString .Values.simulator.image)) -}}
{{- fail "production requires replacing placeholder simulator.image when simulator.enabled=true" -}}
{{- end -}}
{{- if and .Values.ingress.enabled (hasPrefix "REPLACE_WITH" (toString .Values.ingress.className)) -}}
{{- fail "production requires replacing placeholder ingress.className or setting it to an empty string to use the cluster default" -}}
{{- end -}}
{{- if and .Values.ingress.enabled .Values.ingress.tls.enabled (hasPrefix "REPLACE_WITH" (toString .Values.ingress.tls.secretName)) -}}
{{- fail "production requires replacing placeholder ingress.tls.secretName" -}}
{{- end -}}
{{- if and .Values.database.internal.enabled .Values.database.internal.storageClassName (hasPrefix "REPLACE_WITH" (toString .Values.database.internal.storageClassName)) -}}
{{- fail "production requires replacing placeholder database.internal.storageClassName or setting it to an empty string to use the cluster default" -}}
{{- end -}}
{{- if and .Values.persistence.firmware.enabled .Values.persistence.firmware.storageClassName (hasPrefix "REPLACE_WITH" (toString .Values.persistence.firmware.storageClassName)) -}}
{{- fail "production requires replacing placeholder persistence.firmware.storageClassName or setting it to an empty string to use the cluster default" -}}
{{- end -}}
{{- if and (not .Values.database.internal.enabled) (hasPrefix "REPLACE_WITH" (toString .Values.database.external.host)) -}}
{{- fail "production requires replacing placeholder database.external.host" -}}
{{- end -}}
{{- if and (not .Values.database.internal.enabled) (hasPrefix "REPLACE_WITH" (toString .Values.database.external.passwordSecretName)) -}}
{{- fail "production requires replacing placeholder database.external.passwordSecretName" -}}
{{- end -}}
{{- if and (not .Values.redis.internal.enabled) (hasPrefix "REPLACE_WITH" (toString .Values.redis.external.url)) -}}
{{- fail "production requires replacing placeholder redis.external.url" -}}
{{- end -}}
{{- if has .Values.secrets.jwtSecret $weakJwt -}}
{{- fail "production requires a non-placeholder secrets.jwtSecret" -}}
{{- end -}}
{{- if has .Values.secrets.credentialMasterKey $weakCredential -}}
{{- fail "production requires a non-placeholder secrets.credentialMasterKey" -}}
{{- end -}}
{{- if and .Values.database.internal.enabled (eq .Values.secrets.databasePassword "redfish") -}}
{{- fail "production internal database requires a non-placeholder secrets.databasePassword" -}}
{{- end -}}
{{- if and .Values.redis.internal.enabled (not .Values.secrets.redisPassword) -}}
{{- fail "production internal Redis requires secrets.redisPassword" -}}
{{- end -}}
{{- if eq (toString .Values.config.devHeaderAuthEnabled) "true" -}}
{{- fail "production requires config.devHeaderAuthEnabled=false" -}}
{{- end -}}
{{- if and (eq (toString .Values.config.redfishOperationExecutionEnabled) "true") (eq (toString .Values.config.devHeaderAuthEnabled) "true") -}}
{{- fail "Redfish operation execution requires config.devHeaderAuthEnabled=false" -}}
{{- end -}}
{{- if not .Values.secrets.platformAdminToken -}}
{{- fail "production requires secrets.platformAdminToken" -}}
{{- end -}}
{{- if not .Values.networkPolicy.enabled -}}
{{- fail "production requires networkPolicy.enabled=true" -}}
{{- end -}}
{{- if and (not .Values.networkPolicy.ingress.allowAllFrontend) (not .Values.networkPolicy.ingress.frontendCidrs) -}}
{{- fail "production NetworkPolicy requires networkPolicy.ingress.frontendCidrs or networkPolicy.ingress.allowAllFrontend=true" -}}
{{- end -}}
{{- if and (not .Values.networkPolicy.egress.allowAllRedfish) (not .Values.networkPolicy.egress.redfishCidrs) -}}
{{- fail "production NetworkPolicy requires networkPolicy.egress.redfishCidrs or networkPolicy.egress.allowAllRedfish=true" -}}
{{- end -}}
{{- if and (not .Values.database.internal.enabled) (not .Values.database.external.timescaleEnabled) -}}
{{- fail "external production database requires database.external.timescaleEnabled=true because migrations use TimescaleDB hypertables" -}}
{{- end -}}
{{- if and (not .Values.database.internal.enabled) (not .Values.database.external.host) -}}
{{- fail "production external database requires database.external.host" -}}
{{- end -}}
{{- if and (not .Values.database.internal.enabled) (not .Values.database.external.database) -}}
{{- fail "production external database requires database.external.database" -}}
{{- end -}}
{{- if and (not .Values.database.internal.enabled) (not .Values.database.external.username) -}}
{{- fail "production external database requires database.external.username" -}}
{{- end -}}
{{- if and (not .Values.database.internal.enabled) (not .Values.database.external.passwordSecretName) (eq .Values.secrets.databasePassword "redfish") -}}
{{- fail "production external database requires database.external.passwordSecretName or a non-placeholder secrets.databasePassword" -}}
{{- end -}}
{{- if and (not .Values.redis.internal.enabled) (not .Values.redis.external.url) -}}
{{- fail "production external Redis requires redis.external.url" -}}
{{- end -}}
{{- if and (not .Values.database.internal.enabled) (not .Values.networkPolicy.egress.databaseCidrs) -}}
{{- fail "production external database requires networkPolicy.egress.databaseCidrs" -}}
{{- end -}}
{{- if and (not .Values.redis.internal.enabled) (not .Values.networkPolicy.egress.redisCidrs) -}}
{{- fail "production external Redis requires networkPolicy.egress.redisCidrs" -}}
{{- end -}}
{{- end -}}
{{- end -}}
