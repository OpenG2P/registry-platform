{{/*
Create the name of the service account to use
*/}}
{{- define "partnerApi.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{ default (include "common.names.fullname" .) .Values.serviceAccount.name }}
{{- else -}}
{{ default "default" .Values.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{/*
Return the proper Docker Image Registry Secret Names
*/}}
{{- define "partnerApi.imagePullSecrets" -}}
{{- include "common.images.pullSecrets" (dict "images" (list .Values.image .Values.postgresCheckerInit.image) "global" .Values.global) -}}
{{- end -}}

{{/*
Render Env values section
*/}}
{{- define "partnerApi.baseEnvVars" -}}
{{- $context := .context -}}
{{- range $k, $v := .envVars }}
- name: {{ $k }}
{{- if or (kindIs "int64" $v) (kindIs "float64" $v) (kindIs "bool" $v) }}
  value: {{ $v | quote }}
{{- else if kindIs "string" $v }}
  value: {{ include "common.tplvalues.render" ( dict "value" $v "context" $context ) | squote }}
{{- else }}
  valueFrom: {{- include "common.tplvalues.render" ( dict "value" $v "context" $context ) | nindent 4}}
{{- end }}
{{- end }}
{{- end -}}

{{- define "partnerApi.envVars" -}}
{{- $envVars := merge (deepCopy .Values.envVars) (deepCopy .Values.envVarsFrom) -}}
{{- include "registry.dropMasterDataDbEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "registry.dropAweSecretEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "partnerApi.baseEnvVars" (dict "envVars" $envVars "context" $) }}
{{- end -}}

{{/*
Create the name of the service account to use
*/}}
{{- define "beneApi.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{ default (include "common.names.fullname" .) .Values.serviceAccount.name }}
{{- else -}}
{{ default "default" .Values.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{/*
Return the proper Docker Image Registry Secret Names
*/}}
{{- define "beneApi.imagePullSecrets" -}}
{{- include "common.images.pullSecrets" (dict "images" (list .Values.image .Values.postgresCheckerInit.image) "global" .Values.global) -}}
{{- end -}}

{{/*
Render Env values section
*/}}
{{- define "beneApi.baseEnvVars" -}}
{{- $context := .context -}}
{{- range $k, $v := .envVars }}
- name: {{ $k }}
{{- if or (kindIs "int64" $v) (kindIs "float64" $v) (kindIs "bool" $v) }}
  value: {{ $v | quote }}
{{- else if kindIs "string" $v }}
  value: {{ include "common.tplvalues.render" ( dict "value" $v "context" $context ) | squote }}
{{- else }}
  valueFrom: {{- include "common.tplvalues.render" ( dict "value" $v "context" $context ) | nindent 4}}
{{- end }}
{{- end }}
{{- end -}}

{{- define "beneApi.envVars" -}}
{{- $envVars := merge (deepCopy .Values.envVars) (deepCopy .Values.envVarsFrom) -}}
{{- include "registry.dropMasterDataDbEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "registry.dropAweSecretEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "beneApi.baseEnvVars" (dict "envVars" $envVars "context" $) }}
{{- end -}}

{{/*
Create the name of the service account to use
*/}}
{{- define "staffApi.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{ default (include "common.names.fullname" .) .Values.serviceAccount.name }}
{{- else -}}
{{ default "default" .Values.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{/*
Return the proper Docker Image Registry Secret Names
*/}}
{{- define "staffApi.imagePullSecrets" -}}
{{- include "common.images.pullSecrets" (dict "images" (list .Values.image .Values.postgresCheckerInit.image) "global" .Values.global) -}}
{{- end -}}

{{/*
Render Env values section
*/}}
{{- define "staffApi.baseEnvVars" -}}
{{- $context := .context -}}
{{- range $k, $v := .envVars }}
- name: {{ $k }}
{{- if or (kindIs "int64" $v) (kindIs "float64" $v) (kindIs "bool" $v) }}
  value: {{ $v | quote }}
{{- else if kindIs "string" $v }}
  value: {{ include "common.tplvalues.render" ( dict "value" $v "context" $context ) | squote }}
{{- else }}
  valueFrom: {{- include "common.tplvalues.render" ( dict "value" $v "context" $context ) | nindent 4}}
{{- end }}
{{- end }}
{{- end -}}

{{- define "staffApi.envVars" -}}
{{- $envVars := merge (deepCopy .Values.envVars) (deepCopy .Values.envVarsFrom) -}}
{{- include "registry.dropMasterDataDbEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "registry.dropAweSecretEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "staffApi.baseEnvVars" (dict "envVars" $envVars "context" $) }}
{{- end -}}

{{/*
Create the name of the service account to use
*/}}
{{- define "celeryBeat.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{ default (include "common.names.fullname" .) .Values.serviceAccount.name }}
{{- else -}}
{{ default "default" .Values.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{/*
Return the proper Docker Image Registry Secret Names
*/}}
{{- define "celeryBeat.imagePullSecrets" -}}
{{- include "common.images.pullSecrets" (dict "images" (list .Values.image .Values.postgresCheckerInit.image) "global" .Values.global) -}}
{{- end -}}

{{/*
Render Env values section
*/}}
{{- define "celeryBeat.baseEnvVars" -}}
{{- $context := .context -}}
{{- range $k, $v := .envVars }}
- name: {{ $k }}
{{- if or (kindIs "int64" $v) (kindIs "float64" $v) (kindIs "bool" $v) }}
  value: {{ $v | quote }}
{{- else if kindIs "string" $v }}
  value: {{ include "common.tplvalues.render" ( dict "value" $v "context" $context ) | squote }}
{{- else }}
  valueFrom: {{- include "common.tplvalues.render" ( dict "value" $v "context" $context ) | nindent 4}}
{{- end }}
{{- end }}
{{- end -}}

{{- define "celeryBeat.envVars" -}}
{{- $envVars := merge (deepCopy .Values.envVars) (deepCopy .Values.envVarsFrom) -}}
{{- include "registry.dropMasterDataDbEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "registry.dropAweSecretEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "celeryBeat.baseEnvVars" (dict "envVars" $envVars "context" $) }}
{{- end -}}

{{/*
Create the name of the service account to use
*/}}
{{- define "celeryWorker.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{ default (include "common.names.fullname" .) .Values.serviceAccount.name }}
{{- else -}}
{{ default "default" .Values.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{/*
Return the proper Docker Image Registry Secret Names
*/}}
{{- define "celeryWorker.imagePullSecrets" -}}
{{- include "common.images.pullSecrets" (dict "images" (list .Values.image .Values.postgresCheckerInit.image) "global" .Values.global) -}}
{{- end -}}

{{/*
Render Env values section
*/}}
{{- define "celeryWorker.baseEnvVars" -}}
{{- $context := .context -}}
{{- range $k, $v := .envVars }}
- name: {{ $k }}
{{- if or (kindIs "int64" $v) (kindIs "float64" $v) (kindIs "bool" $v) }}
  value: {{ $v | quote }}
{{- else if kindIs "string" $v }}
  value: {{ include "common.tplvalues.render" ( dict "value" $v "context" $context ) | squote }}
{{- else }}
  valueFrom: {{- include "common.tplvalues.render" ( dict "value" $v "context" $context ) | nindent 4}}
{{- end }}
{{- end }}
{{- end -}}

{{- define "celeryWorker.envVars" -}}
{{- $envVars := merge (deepCopy .Values.envVars) (deepCopy .Values.envVarsFrom) -}}
{{- include "registry.dropMasterDataDbEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "registry.dropAweSecretEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "celeryWorker.baseEnvVars" (dict "envVars" $envVars "context" $) }}
{{- end -}}

{{/*
Create the name of the service account to use
*/}}
{{- define "staffUi.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{ default (include "common.names.fullname" .) .Values.serviceAccount.name }}
{{- else -}}
{{ default "default" .Values.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{/*
Return the proper Docker Image Registry Secret Names
*/}}
{{- define "staffUi.imagePullSecrets" -}}
{{- include "common.images.pullSecrets" (dict "images" (list .Values.image) "global" .Values.global) -}}
{{- end -}}

{{/*
Render Env values section
*/}}
{{- define "staffUi.baseEnvVars" -}}
{{- $context := .context -}}
{{- range $k, $v := .envVars }}
- name: {{ $k }}
{{- if or (kindIs "int64" $v) (kindIs "float64" $v) (kindIs "bool" $v) }}
  value: {{ $v | quote }}
{{- else if kindIs "string" $v }}
  value: {{ include "common.tplvalues.render" ( dict "value" $v "context" $context ) | squote }}
{{- else }}
  valueFrom: {{- include "common.tplvalues.render" ( dict "value" $v "context" $context ) | nindent 4}}
{{- end }}
{{- end }}
{{- end -}}

{{- define "staffUi.envVars" -}}
{{- $envVars := merge (deepCopy .Values.envVars) (deepCopy .Values.envVarsFrom) -}}
{{- include "registry.dropMasterDataDbEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "registry.dropAweSecretEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "staffUi.baseEnvVars" (dict "envVars" $envVars "context" $) }}
{{- end -}}

{{/*
Sanity suite env, for the sanity test Job (smoke checks only).
*/}}
{{- define "registrySanity.env" -}}
- name: SANITY_PARTNER_BASE_URL
  value: {{ tpl .Values.sanity.partnerBaseUrl $ | quote }}
- name: SANITY_VERIFY_TLS
  value: {{ .Values.sanity.verifyTls | quote }}
- name: SANITY_FAIL_ON_ERROR
  value: {{ .Values.sanity.failOnError | quote }}
- name: SANITY_READINESS_TIMEOUT
  value: {{ .Values.sanity.readinessTimeout | quote }}
{{- if .Values.agentPortalApi.enabled }}
# Agent Portal API (VC issuance). Set only when the component is deployed;
# without it the Agent Portal checks skip.
- name: SANITY_AGENT_BASE_URL
  value: "http://{{ .Release.Name }}-agent-portal-api"
{{- end }}
{{- end -}}

{{/*
Agent Portal API helpers (VC issuance). Mirrors the other audiences; agents are
a distinct audience with their own realm, so they get their own component.
*/}}
{{- define "agentPortalApi.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{ default (include "common.names.fullname" .) .Values.serviceAccount.name }}
{{- else -}}
{{ default "default" .Values.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "agentPortalApi.imagePullSecrets" -}}
{{- include "common.images.pullSecrets" (dict "images" (list .Values.image .Values.postgresCheckerInit.image) "global" .Values.global) -}}
{{- end -}}

{{- define "agentPortalApi.baseEnvVars" -}}
{{- $context := .context -}}
{{- range $k, $v := .envVars }}
- name: {{ $k }}
{{- if or (kindIs "int64" $v) (kindIs "float64" $v) (kindIs "bool" $v) }}
  value: {{ $v | quote }}
{{- else if kindIs "string" $v }}
  value: {{ include "common.tplvalues.render" ( dict "value" $v "context" $context ) | squote }}
{{- else }}
  valueFrom: {{- include "common.tplvalues.render" ( dict "value" $v "context" $context ) | nindent 4}}
{{- end }}
{{- end }}
{{- end -}}

{{- define "agentPortalApi.envVars" -}}
{{- $envVars := merge (deepCopy .Values.envVars) (deepCopy .Values.envVarsFrom) -}}
{{- include "registry.dropMasterDataDbEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "registry.dropAweSecretEnv" (dict "envVars" $envVars "global" .Values.global) -}}
{{- include "agentPortalApi.baseEnvVars" (dict "envVars" $envVars "context" $) }}
{{- end -}}

{{/*
Agent Portal UI helpers. A Next.js server like the staff UI, configured from
pod env at request time so one image serves every environment.
*/}}
{{- define "agentPortalUi.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{ default (include "common.names.fullname" .) .Values.serviceAccount.name }}
{{- else -}}
{{ default "default" .Values.serviceAccount.name }}
{{- end -}}
{{- end -}}

{{- define "agentPortalUi.imagePullSecrets" -}}
{{- include "common.images.pullSecrets" (dict "images" (list .Values.image) "global" .Values.global) -}}
{{- end -}}

{{- define "agentPortalUi.envVars" -}}
{{- range $k, $v := .Values.envVars }}
- name: {{ $k }}
{{- if or (kindIs "int64" $v) (kindIs "float64" $v) (kindIs "bool" $v) }}
  value: {{ $v | quote }}
{{- else if kindIs "string" $v }}
  value: {{ include "common.tplvalues.render" ( dict "value" $v "context" $ ) | squote }}
{{- else }}
  valueFrom: {{- include "common.tplvalues.render" ( dict "value" $v "context" $ ) | nindent 4}}
{{- end }}
{{- end }}
{{- end -}}

{{/*
Master Data database settings (*_MASTER_DATA_DB_*) only when the registry reads
MDS's database directly (global.masterDataReadMode = db, the rollback). In api
mode (the default) every Master Data read goes through MDS's API, so the pods get
no MDS database credentials at all. Removes the keys from the given (copied) map.
*/}}
{{- define "registry.dropMasterDataDbEnv" -}}
{{- $envVars := .envVars -}}
{{- if ne (lower (toString (.global.masterDataReadMode | default "api"))) "db" -}}
{{- range $k := keys $envVars -}}
{{- if contains "_MASTER_DATA_DB_" $k -}}
{{- $_ := unset $envVars $k -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/*
Drop env vars that reference AWE-only Secrets when AWE is disabled.

The callback HMAC Secret (`global.aweCallbackHmacSecretName`) is only minted by
templates/awe-callback-hmac-secret.yaml when `global.aweEnabled` is true. A
component's `envVarsFrom` that still references it non-optionally would leave
the pod in CreateContainerConfigError, so with AWE off every `*_AWE_CALLBACK_HMAC_SECRET`
entry (and any other entry whose secretKeyRef names that Secret) is removed.
*/}}
{{- define "registry.dropAweSecretEnv" -}}
{{- $envVars := .envVars -}}
{{- if not .global.aweEnabled -}}
{{- range $k, $v := $envVars -}}
{{- if contains "_AWE_CALLBACK_HMAC_SECRET" $k -}}
{{- $_ := unset $envVars $k -}}
{{- else if kindIs "map" $v -}}
{{- $ref := get $v "secretKeyRef" -}}
{{- if and (kindIs "map" $ref) (contains "aweCallbackHmacSecretName" (toString (get $ref "name"))) -}}
{{- $_ := unset $envVars $k -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/*
Public hostname of one of this registry's APIs: the registry hostname with
"-<name>-api" after its first label, so a person-facing host has a plain name
and a headless one ends in "-api" (one DNS label, so a *.<Base Domain> wildcard
certificate covers it).
  agents.trial.openg2p.org + "staff" -> agents-staff-api.trial.openg2p.org
Called from tpl-rendered values, with the root context:
  {{ include "openg2p-registry.apiHostname" (dict "name" "staff" "context" $) }}
Only .Values.global is read: it stays un-boxed in the component templates'
rebound context (see the note under partnerApi.istio in values.yaml).
*/}}
{{- define "openg2p-registry.apiHostname" -}}
{{- $registryHostname := tpl .context.Values.global.registryHostname .context -}}
{{- regexReplaceAll "^([^.]+)" $registryHostname (printf "${1}-%s-api" .name) -}}
{{- end -}}
