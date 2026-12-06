#!/usr/bin/env bash
# E0/E1/E2/E3/E4/E5/E6 end-to-end walkthrough against the running Docker Compose stack,
# going through the Vite proxy exactly as the browser would.
set -u
BASE=http://localhost:5173
RUN=$(date +%s)
WORK=$(mktemp -d)
FAILS=0

check() { # name expected actual
  if [ "$2" = "$3" ]; then echo "PASS  $1 ($3)"; else echo "FAIL  $1 (expected $2, got $3)"; FAILS=$((FAILS+1)); fi
}
csrf() { grep csrftoken "$WORK/$1" | awk '{print $7}' | tail -1; }
call() { # jar method path [json] -> prints status, body in $WORK/last
  local jar=$WORK/$1 method=$2 path=$3 data=${4:-}
  [ -f "$jar" ] || curl -s -c "$jar" -b "$jar" "$BASE/api/auth/csrf/" > /dev/null
  if [ "$method" = GET ]; then
    curl -s -o "$WORK/last" -w "%{http_code}" -c "$jar" -b "$jar" "$BASE$path"
  else
    curl -s -o "$WORK/last" -w "%{http_code}" -c "$jar" -b "$jar" -X "$method" \
      -H "Content-Type: application/json" -H "Origin: $BASE" -H "X-CSRFToken: $(csrf "$1")" \
      ${data:+-d "$data"} "$BASE$path"
  fi
}
last_link() { # pattern -> newest matching link from console e-mails
  docker compose logs backend --no-log-prefix 2>/dev/null | grep -o "$1[^ ]*" | tail -1
}

wait_for() { # name expected command... -> polls up to ~20 s until the command prints the expected value
  local name=$1 expected=$2 actual=; shift 2
  for _ in $(seq 1 20); do actual=$("$@"); [ "$actual" = "$expected" ] && break; sleep 1; done
  check "$name" "$expected" "$actual"
}
panel_has() { # jar path pattern -> yes/no
  call "$1" GET "$2" > /dev/null; grep -Eq "$3" "$WORK/last" && echo yes || echo no
}
sign() { printf '%s' "$1" | openssl dgst -sha256 -hmac "dev-app-secret" | awk '{print $NF}'; }
webhook() { # body [signature-hex] -> status (calls the backend directly, as Meta would)
  local sig=${2:-$(sign "$1")}
  curl -s -o /dev/null -w "%{http_code}" -X POST "http://localhost:8000/api/whatsapp/webhook/"     -H "Content-Type: application/json" -H "X-Hub-Signature-256: sha256=$sig" -d "$1"
}

PW=Walkthrough-pass-123
A_ADMIN=dono-$RUN@alfa.local; B_ADMIN=dono-$RUN@beta.local; A_MGR=gerente-$RUN@alfa.local

echo "== 1. Provisionamento interno de dois restaurantes"
docker compose exec -T backend python manage.py provision_tenant --name "Alfa $RUN" --slug "alfa-$RUN" --admin-email "$A_ADMIN" > "$WORK/prov-$A_ADMIN" 2>&1
check "provision alfa" 0 $?
docker compose exec -T backend python manage.py provision_tenant --name "Beta $RUN" --slug "beta-$RUN" --admin-email "$B_ADMIN" > "$WORK/prov-$B_ADMIN" 2>&1
check "provision beta" 0 $?
docker compose exec -T backend python manage.py provision_tenant --name "Dup" --slug "alfa-$RUN" --admin-email "x-$RUN@x.local" > /dev/null 2>&1
check "provision duplicate slug rejected" 1 $?

echo "== 2. Primeiro acesso do administrador pelo link de definição de senha"
for who in "$A_ADMIN" "$B_ADMIN"; do
  link=$(grep -o "/redefinir-senha/confirmar/[^ ]*" "$WORK/prov-$who" | tail -1 | tr -d '')
  uid=$(echo "$link" | cut -d/ -f4); tok=$(echo "$link" | cut -d/ -f5)
  check "reset link for $who present" yes "$([ -n "$uid" ] && [ -n "$tok" ] && echo yes || echo no)"
  check "admin sets password ($who)" 200 "$(call anon POST /api/auth/password-reset/confirm/ "{\"uid\":\"$uid\",\"token\":\"$tok\",\"password\":\"$PW\"}")"
done

echo "== 3. Login do admin Alfa e convite de gerente"
check "admin alfa login" 200 "$(call adminA POST /api/auth/login/ "{\"email\":\"$A_ADMIN\",\"password\":\"$PW\"}")"
check "admin alfa /me" 200 "$(call adminA GET /api/auth/me/)"
check "invite manager" 201 "$(call adminA POST /api/auth/invitations/ "{\"email\":\"$A_MGR\",\"role\":\"manager\"}")"
token=$(last_link "/aceitar-convite?token=" | sed 's/.*token=//')
check "accept invitation" 200 "$(call anon2 POST /api/auth/invitations/accept/ "{\"token\":\"$token\",\"password\":\"$PW\"}")"
check "invitation token reuse rejected" 400 "$(call anon3 POST /api/auth/invitations/accept/ "{\"token\":\"$token\",\"password\":\"$PW\"}")"

echo "== 4. Sessão única e logout"
check "manager login (device 1)" 200 "$(call mgr1 POST /api/auth/login/ "{\"email\":\"$A_MGR\",\"password\":\"$PW\"}")"
check "manager /me device 1" 200 "$(call mgr1 GET /api/auth/me/)"
check "manager login (device 2)" 200 "$(call mgr2 POST /api/auth/login/ "{\"email\":\"$A_MGR\",\"password\":\"$PW\"}")"
check "device 1 session revoked" 403 "$(call mgr1 GET /api/auth/me/)"
check "device 2 still valid" 200 "$(call mgr2 GET /api/auth/me/)"
check "manager forbidden on employees" 403 "$(call mgr2 GET /api/employees/)"
check "manager logout" 200 "$(call mgr2 POST /api/auth/logout/)"
check "after logout /me" 403 "$(call mgr2 GET /api/auth/me/)"
check "wrong password generic error" 400 "$(call bad POST /api/auth/login/ "{\"email\":\"$A_MGR\",\"password\":\"nope-nope-nope\"}")"

echo "== 5. Isolamento entre restaurantes"
call adminA GET /api/employees/ > /dev/null
alfa_ids=$(grep -o '"id":[0-9]*' "$WORK/last" | cut -d: -f2 | tr '\n' ' ')
check "admin alfa sees 2 employees" 2 "$(echo $alfa_ids | wc -w)"
check "admin beta login" 200 "$(call adminB POST /api/auth/login/ "{\"email\":\"$B_ADMIN\",\"password\":\"$PW\"}")"
call adminB GET "/api/employees/?tenant_id=1" > /dev/null
check "admin beta list ignores tenant_id param (1 employee)" 1 "$(grep -o '"id":[0-9]*' "$WORK/last" | wc -l)"
for id in $alfa_ids; do
  check "beta GET alfa employee $id" 404 "$(call adminB GET /api/employees/$id/)"
  check "beta PATCH alfa employee $id" 404 "$(call adminB PATCH /api/employees/$id/ '{"is_active":false}')"
  check "beta revoke alfa sessions $id" 404 "$(call adminB POST /api/employees/$id/revoke-sessions/)"
done
call adminA GET /api/employees/ > /dev/null
check "alfa employees still active" 0 "$(grep -c '"is_active":false' "$WORK/last")"

echo "== 6. Auditoria"
call adminA GET /api/audit-events/ > /dev/null
for action in tenant.provisioned invitation.created invitation.accepted session.login session.logout authorization.denied; do
  check "audit has $action" yes "$(grep -q "\"$action\"" "$WORK/last" && echo yes || echo no)"
done
check "audit has no password" 0 "$(grep -c "$PW" "$WORK/last")"

echo "== 7. Configuração operacional (E2) pelo proxy"
check "alfa status: reservations disabled at start" yes "$(call adminA GET /api/config/status/ >/dev/null; grep -q '"reservations_enabled":false' "$WORK/last" && echo yes || echo no)"
# Regras de reserva: publicar com campos faltando é recusado; depois do preenchimento passa.
check "rules draft create" 201 "$(call adminA POST /api/config/reservation-rules/draft/)"
check "rules draft partial save" 200 "$(call adminA PUT /api/config/reservation-rules/draft/ '{"total_capacity":40}')"
check "rules publish with missing fields" 400 "$(call adminA POST /api/config/reservation-rules/publish/)"
check "rules draft complete save" 200 "$(call adminA PUT /api/config/reservation-rules/draft/ '{"total_capacity":40,"max_reservations_per_slot":6,"slot_interval_minutes":30,"booking_window_minutes":60,"late_tolerance_minutes":15}')"
check "rules publish complete" 200 "$(call adminA POST /api/config/reservation-rules/publish/)"
# Horários com dois períodos.
check "hours draft create" 201 "$(call adminA POST /api/config/hours/draft/)"
check "hours draft save two periods" 200 "$(call adminA PUT /api/config/hours/draft/ '{"weekly":[{"weekday":4,"opens_at":"11:30","closes_at":"15:00"},{"weekday":4,"opens_at":"18:00","closes_at":"23:00"}],"exceptions":[]}')"
check "hours publish" 200 "$(call adminA POST /api/config/hours/publish/)"
check "hours read published" 200 "$(call adminA GET /api/config/hours/)"
check "hours times returned as HH:MM (no seconds)" yes "$(grep -q '"opens_at":"11:30"' "$WORK/last" && ! grep -Eq '"(opens_at|closes_at)":"[0-9]{2}:[0-9]{2}:[0-9]{2}"' "$WORK/last" && echo yes || echo no)"
check "hours has two periods" 2 "$(grep -o '"weekday":4' "$WORK/last" | wc -l | tr -d ' ')"
check "holidays list" 200 "$(call adminA GET '/api/config/hours/holidays/?year=2026')"
check "carnival is ponto facultativo" yes "$(grep -q '"date":"2026-02-17","name":"Carnaval","kind":"ponto facultativo"' "$WORK/last" && echo yes || echo no)"
check "christmas is feriado" yes "$(grep -q '"date":"2026-12-25","name":"Natal","kind":"feriado"' "$WORK/last" && echo yes || echo no)"
# Cardápio: bebida com preço, carne sem preço (incluída no rodízio).
check "menu draft create" 201 "$(call adminA POST /api/config/menu/draft/)"
check "menu draft save" 200 "$(call adminA PUT /api/config/menu/draft/ '{"categories":[{"key":null,"name":"Bebidas","position":0,"items":[{"key":null,"name":"Refrigerante","description":"Lata 350 ml","price_cents":600,"position":0}]},{"key":null,"name":"Carnes","position":1,"items":[{"key":null,"name":"Picanha","description":"","price_cents":null,"position":0}]}]}')"
check "menu publish" 200 "$(call adminA POST /api/config/menu/publish/)"
check "menu read published" 200 "$(call adminA GET /api/config/menu/)"
check "drink has price 600" yes "$(grep -Eq '"name":"Refrigerante"[^}]*"price_cents":600' "$WORK/last" && echo yes || echo no)"
check "meat has no price" yes "$(grep -Eq '"name":"Picanha"[^}]*"price_cents":null' "$WORK/last" && echo yes || echo no)"
check "alfa status: reservations enabled" yes "$(call adminA GET /api/config/status/ >/dev/null; grep -q '"reservations_enabled":true' "$WORK/last" && echo yes || echo no)"
# Gerente: lê, mas não altera.
check "manager login" 200 "$(call mgr3 POST /api/auth/login/ "{\"email\":\"$A_MGR\",\"password\":\"$PW\"}")"
check "manager reads published menu" 200 "$(call mgr3 GET /api/config/menu/)"
check "manager sees published menu content" yes "$(grep -q 'Refrigerante' "$WORK/last" && echo yes || echo no)"
check "manager cannot create draft" 403 "$(call mgr3 POST /api/config/menu/draft/)"
# Beta não enxerga nada do Alfa.
check "beta reads menu" 200 "$(call adminB GET /api/config/menu/)"
check "beta menu published is null" yes "$(grep -q '"published":null' "$WORK/last" && echo yes || echo no)"
check "beta status: reservations disabled" yes "$(call adminB GET /api/config/status/ >/dev/null; grep -q '"reservations_enabled":false' "$WORK/last" && echo yes || echo no)"

echo "== 8. WhatsApp (E3): conexão, webhook assinado, boas-vindas e isolamento"
PNID="pnid-$RUN"; WAMID="wamid.e2e-$RUN"; WA_FROM=5511999$((RUN % 1000000))
check "alfa whatsapp: not_connected at start" yes "$(panel_has adminA /api/whatsapp/ '"status":"not_connected"')"
docker compose exec -T -e WHATSAPP_ACCESS_TOKEN=fake backend python manage.py connect_whatsapp   --restaurant "alfa-$RUN" --phone-number-id "$PNID" --waba-id "waba-$RUN" --display-phone "+55 11 3000-0000" > /dev/null 2>&1
check "connect_whatsapp alfa" 0 $?
check "alfa whatsapp: connecting" yes "$(panel_has adminA /api/whatsapp/ '"status":"connecting"')"
check "admin sets welcome message" 200 "$(call adminA PATCH /api/whatsapp/settings/ '{"assistant_name":"Sofia","welcome_message":"Ola! Sou a assistente do restaurante."}')"
check "welcome message saved" yes "$(grep -q 'Sou a assistente' "$WORK/last" && echo yes || echo no)"
BODY=$(printf '{"object":"whatsapp_business_account","entry":[{"id":"waba-%s","changes":[{"field":"messages","value":{"messaging_product":"whatsapp","metadata":{"display_phone_number":"551130000000","phone_number_id":"%s"},"contacts":[{"wa_id":"%s","profile":{"name":"Cliente E2E"}}],"messages":[{"id":"%s","from":"%s","timestamp":"%s","type":"text","text":{"body":"Oi, quero reservar"}}]}}]}]}' "$RUN" "$PNID" "$WA_FROM" "$WAMID" "$WA_FROM" "$(date +%s)")
check "signed webhook accepted" 200 "$(webhook "$BODY")"
wait_for "alfa whatsapp becomes active" yes panel_has adminA /api/whatsapp/ '"status":"active"'
wait_for "inbound message listed" yes panel_has adminA /api/whatsapp/messages/ '"direction":"inbound"[^}]*"text":"Oi, quero reservar"'
wait_for "welcome listed as sent" yes panel_has adminA /api/whatsapp/messages/ '"is_welcome":true[^}]*"status":"sent"'
count_msgs() { call adminA GET /api/whatsapp/messages/ > /dev/null; grep -o '"direction"' "$WORK/last" | wc -l | tr -d ' '; }
check "two messages after first delivery (inbound + welcome)" 2 "$(count_msgs)"
check "same webhook delivered again" 200 "$(webhook "$BODY")"
sleep 3
check "redelivery does not add messages" 2 "$(count_msgs)"
check "wrong signature rejected" 403 "$(webhook "$BODY" 0000000000000000000000000000000000000000000000000000000000000000)"
check "unsigned webhook rejected" 403 "$(curl -s -o /dev/null -w "%{http_code}" -X POST http://localhost:8000/api/whatsapp/webhook/ -H "Content-Type: application/json" -d "$BODY")"
check "verify challenge" yes "$(curl -s "http://localhost:8000/api/whatsapp/webhook/?hub.mode=subscribe&hub.verify_token=dev-verify-token&hub.challenge=abc123" | grep -qx abc123 && echo yes || echo no)"
check "verify challenge wrong token" 403 "$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:8000/api/whatsapp/webhook/?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=abc123")"
check "no raw phone in messages API" 0 "$(call adminA GET /api/whatsapp/messages/ > /dev/null; grep -c "$WA_FROM" "$WORK/last")"
check "manager reads whatsapp" 200 "$(call mgr3 GET /api/whatsapp/)"
check "manager cannot edit whatsapp settings" 403 "$(call mgr3 PATCH /api/whatsapp/settings/ '{"assistant_name":"X"}')"
check "manager cannot disconnect" 403 "$(call mgr3 POST /api/whatsapp/disconnect/)"
check "beta whatsapp: not_connected" yes "$(panel_has adminB /api/whatsapp/ '"status":"not_connected"')"
check "beta messages empty" yes "$(call adminB GET /api/whatsapp/messages/ > /dev/null; grep -q '"results":\[\]' "$WORK/last" && echo yes || echo no)"
check "admin alfa disconnects" 200 "$(call adminA POST /api/whatsapp/disconnect/)"
check "alfa whatsapp: disconnected, history kept" yes "$(panel_has adminA /api/whatsapp/ '"status":"disconnected"')"
check "history kept after disconnect" 2 "$(count_msgs)"

echo "== 9. Conversas e atendimento humano (E4)"
A_ATT=atendente-$RUN@alfa.local
E4_WA=5511988$((RUN % 1000000)); E4_NAME="Cliente E4 $RUN"
check "invite attendant" 201 "$(call adminA POST /api/auth/invitations/ "{\"email\":\"$A_ATT\",\"role\":\"attendant\"}")"
token=$(last_link "/aceitar-convite?token=" | sed 's/.*token=//')
check "accept attendant invitation" 200 "$(call anon4 POST /api/auth/invitations/accept/ "{\"token\":\"$token\",\"password\":\"$PW\"}")"
check "attendant login" 200 "$(call att POST /api/auth/login/ "{\"email\":\"$A_ATT\",\"password\":\"$PW\"}")"
docker compose exec -T -e WHATSAPP_ACCESS_TOKEN=fake backend python manage.py connect_whatsapp   --restaurant "alfa-$RUN" --phone-number-id "pnid2-$RUN" --waba-id "waba2-$RUN" --display-phone "+55 11 3000-0000" > /dev/null 2>&1
check "connect_whatsapp alfa again" 0 $?
inbound() { # wamid text -> status
  webhook "$(printf '{"object":"whatsapp_business_account","entry":[{"id":"waba2-%s","changes":[{"field":"messages","value":{"messaging_product":"whatsapp","metadata":{"display_phone_number":"551130000000","phone_number_id":"pnid2-%s"},"contacts":[{"wa_id":"%s","profile":{"name":"%s"}}],"messages":[{"id":"%s","from":"%s","timestamp":"%s","type":"text","text":{"body":"%s"}}]}}]}]}' "$RUN" "$RUN" "$E4_WA" "$E4_NAME" "$1" "$E4_WA" "$(date +%s)" "$2")"
}
check "customer message accepted" 200 "$(inbound "wamid.e4a-$RUN" "Quero falar com uma pessoa")"
conv_id() { call adminA GET "/api/whatsapp/conversations/?status=$1" > /dev/null; grep -o "\"id\":[0-9]*,\"status\":\"$1\",\"contact\":\"$E4_NAME\"" "$WORK/last" | head -1 | grep -o '"id":[0-9]*' | cut -d: -f2; }
wait_for "conversation waits for a human" yes panel_has adminA "/api/whatsapp/conversations/?status=waiting_human" "\"contact\":\"$E4_NAME\""
CID=$(conv_id waiting_human)
check "conversation id found" yes "$([ -n "$CID" ] && echo yes || echo no)"
check "counts.waiting_human >= 1" yes "$(call adminA GET /api/whatsapp/conversations/ > /dev/null; n=$(grep -o '"waiting_human":[0-9]*' "$WORK/last" | cut -d: -f2); [ "${n:-0}" -ge 1 ] && echo yes || echo no)"
check "attendant assumes" 200 "$(call att POST /api/whatsapp/conversations/$CID/assume/)"
check "manager assume gets 409" 409 "$(call mgr3 POST /api/whatsapp/conversations/$CID/assume/)"
check "attendant replies" 201 "$(call att POST /api/whatsapp/conversations/$CID/reply/ '{"text":"Ola, aqui e o atendente"}')"
wait_for "human reply sent" yes panel_has att /api/whatsapp/conversations/$CID/ '"text":"Ola, aqui e o atendente"[^}]*"status":"sent"'
check "manager transfers to self" 200 "$(call mgr3 POST /api/whatsapp/conversations/$CID/transfer/)"
check "attendant reply after transfer gets 409" 409 "$(call att POST /api/whatsapp/conversations/$CID/reply/ '{"text":"Ainda aqui?"}')"
check "manager closes" 200 "$(call mgr3 POST /api/whatsapp/conversations/$CID/close/)"
check "customer writes again" 200 "$(inbound "wamid.e4b-$RUN" "Mais uma duvida")"
wait_for "closed conversation returns to waiting_human" yes panel_has adminA "/api/whatsapp/conversations/?status=waiting_human" "\"contact\":\"$E4_NAME\""
check "beta admin gets 404 on alfa conversation" 404 "$(call adminB GET /api/whatsapp/conversations/$CID/)"
check "beta conversation list has no alfa contact" 0 "$(call adminB GET /api/whatsapp/conversations/ > /dev/null; grep -c "$E4_NAME" "$WORK/last")"

echo "== 10. Respostas automáticas da IA (E5, modo falso)"
E5_TEXT_NAME="Cliente E5 texto $RUN"; E5_TEXT_WA=5511977$((RUN % 1000000))
E5_HAND_NAME="Cliente E5 atendente $RUN"; E5_HAND_WA=5511966$((RUN % 1000000))
E5_AUDIO_NAME="Cliente E5 audio $RUN"; E5_AUDIO_WA=5511955$((RUN % 1000000))
e5_inbound() { # wa_id name wamid message-json-fragment -> status
  webhook "$(printf '{"object":"whatsapp_business_account","entry":[{"id":"waba2-%s","changes":[{"field":"messages","value":{"messaging_product":"whatsapp","metadata":{"display_phone_number":"551130000000","phone_number_id":"pnid2-%s"},"contacts":[{"wa_id":"%s","profile":{"name":"%s"}}],"messages":[{"id":"%s","from":"%s","timestamp":"%s",%s}]}}]}]}' "$RUN" "$RUN" "$1" "$2" "$3" "$1" "$(date +%s)" "$4")"
}
e5_conv_id() { # name status -> conversation id
  call adminA GET "/api/whatsapp/conversations/?status=$2" > /dev/null
  grep -o "\"id\":[0-9]*,\"status\":\"$2\",\"contact\":\"$1\"" "$WORK/last" | head -1 | grep -o '"id":[0-9]*' | cut -d: -f2
}
AUTO_TEXT='"text":"Resposta autom.+tica de teste\."'
check "manager cannot enable the assistant" 403 "$(call mgr3 PATCH /api/whatsapp/settings/ '{"assistant_enabled":true}')"
check "admin enables the assistant" 200 "$(call adminA PATCH /api/whatsapp/settings/ '{"assistant_enabled":true}')"
check "assistant_enabled saved" yes "$(panel_has adminA /api/whatsapp/ '"assistant_enabled":true')"

check "customer text accepted" 200 "$(e5_inbound "$E5_TEXT_WA" "$E5_TEXT_NAME" "wamid.e5a-$RUN" '"type":"text","text":{"body":"Qual o horario de voces?"}')"
wait_for "automatic answer listed" yes panel_has adminA /api/whatsapp/messages/ "$AUTO_TEXT[^}]*\"status\":\"(pending|sent)\""
wait_for "automatic answer reaches the customer" yes panel_has adminA /api/whatsapp/messages/ "$AUTO_TEXT[^}]*\"status\":\"sent\""
E5_TEXT_CID=$(e5_conv_id "$E5_TEXT_NAME" automation)
check "text conversation stays in automation" yes "$([ -n "$E5_TEXT_CID" ] && echo yes || echo no)"

check "customer asks for an attendant" 200 "$(e5_inbound "$E5_HAND_WA" "$E5_HAND_NAME" "wamid.e5b-$RUN" '"type":"text","text":{"body":"Quero um atendente, por favor"}')"
wait_for "conversation waits for a human" yes panel_has adminA "/api/whatsapp/conversations/?status=waiting_human" "\"contact\":\"$E5_HAND_NAME\""
E5_CID=$(e5_conv_id "$E5_HAND_NAME" waiting_human)
check "handoff conversation id found" yes "$([ -n "$E5_CID" ] && echo yes || echo no)"
check "handoff reason is shown" yes "$(panel_has adminA /api/whatsapp/conversations/$E5_CID/ '"handoff_reason":"Cliente pediu atendente"')"
wait_for "handoff notice sent to the customer" yes panel_has adminA /api/whatsapp/conversations/$E5_CID/ '"text":"[^"]*Vou chamar um funcion[^"]*"[^}]*"status":"sent"'

check "customer sends an audio" 200 "$(e5_inbound "$E5_AUDIO_WA" "$E5_AUDIO_NAME" "wamid.e5c-$RUN" '"type":"audio","audio":{"id":"media-'"$RUN"'","mime_type":"audio/ogg; codecs=opus","voice":true}')"
wait_for "audio transcript stored" yes panel_has adminA /api/whatsapp/messages/ '"kind":"audio"[^}]*"transcript":"Transcri.+o de teste\."'
E5_AUDIO_CID=$(e5_conv_id "$E5_AUDIO_NAME" automation)
check "audio conversation id found" yes "$([ -n "$E5_AUDIO_CID" ] && echo yes || echo no)"
wait_for "audio answered automatically" yes panel_has adminA /api/whatsapp/conversations/$E5_AUDIO_CID/ "$AUTO_TEXT"

check "beta messages still empty" yes "$(call adminB GET /api/whatsapp/messages/ > /dev/null; grep -q '"results":\[\]' "$WORK/last" && echo yes || echo no)"
check "beta conversation list has no E5 contact" 0 "$(call adminB GET /api/whatsapp/conversations/ > /dev/null; grep -c "Cliente E5" "$WORK/last")"
check "beta gets 404 on alfa E5 conversation" 404 "$(call adminB GET /api/whatsapp/conversations/$E5_CID/)"

echo "== 11. Reservas no painel (E6, parte 1)"
# Cada execução cria restaurantes novos, então a data fixa não colide com execuções anteriores.
# Usa os horários e as regras publicados na seção 7 (sexta: 11:30-15:00 e 18:00-23:00; capacidade 40).
E6_DAY=$(date -d "+30 days" +%F); while [ "$(date -d "$E6_DAY" +%u)" != 5 ]; do E6_DAY=$(date -d "$E6_DAY +1 day" +%F); done
E6_MONTH=${E6_DAY%-??}
e6_body() { # name phone time party [extra-json-fields] -> request body
  printf '{"customer_name":"%s","contact_phone":"%s","date":"%s","time":"%s","party_size":%s%s}' "$1" "$2" "$E6_DAY" "$3" "$4" "${5:+,$5}"
}
e6_id() { grep -o '"id":[0-9]*' "$WORK/last" | head -1 | cut -d: -f2; }
check "attendant creates a valid reservation" 201 "$(call att POST /api/reservations/ "$(e6_body "Cliente E6 $RUN" 11987650001 12:00 4)")"
E6_FIRST=$(e6_id)
check "valid reservation is confirmed" yes "$(grep -q '"status":"confirmed"' "$WORK/last" && echo yes || echo no)"
check "manager creates a group of 10 (11:30)" 201 "$(call mgr3 POST /api/reservations/ "$(e6_body "Grupo A $RUN" 11987650002 11:30 10)")"
check "group of 10 has the large group alert" yes "$(grep -q '"large_group_alert":true' "$WORK/last" && echo yes || echo no)"
check "manager creates a group of 10 (12:30)" 201 "$(call mgr3 POST /api/reservations/ "$(e6_body "Grupo B $RUN" 11987650003 12:30 10)")"
check "manager creates a group of 10 (12:00)" 201 "$(call mgr3 POST /api/reservations/ "$(e6_body "Grupo C $RUN" 11987650004 12:00 10)")"
OVER=$(e6_body "Grupo D $RUN" 11987650005 12:30 10)
check "reservation over capacity is refused" 409 "$(call att POST /api/reservations/ "$OVER")"
check "refusal reports over_capacity" yes "$(grep -q '"code":"over_capacity"' "$WORK/last" && echo yes || echo no)"
check "refusal is not forceable by attendant" yes "$(grep -q '"forceable":false' "$WORK/last" && echo yes || echo no)"
check "attendant gets 403 when forcing" 403 "$(call att POST /api/reservations/ "$(e6_body "Grupo D $RUN" 11987650005 12:30 10 '"force":true')")"
check "forbidden force mentions the rule" yes "$(grep -q 'Só administrador ou gerente' "$WORK/last" && echo yes || echo no)"
check "manager sees the refusal as forceable" yes "$(call mgr3 POST /api/reservations/ "$OVER" > /dev/null; grep -q '"forceable":true' "$WORK/last" && echo yes || echo no)"
check "manager forces the reservation" 201 "$(call mgr3 POST /api/reservations/ "$(e6_body "Grupo D $RUN" 11987650005 12:30 10 '"force":true')")"
check "forced reservation is flagged" yes "$(grep -q '"forced":true' "$WORK/last" && grep -q 'over_capacity' "$WORK/last" && echo yes || echo no)"
check "large group (12) as pending" 201 "$(call att POST /api/reservations/ "$(e6_body "Grupo E $RUN" 11987650006 18:00 12 '"to_pending":true')")"
E6_PEND=$(e6_id)
check "group of 12 is pending" yes "$(grep -q '"status":"pending"' "$WORK/last" && echo yes || echo no)"
check "attendant cannot approve" 403 "$(call att POST /api/reservations/$E6_PEND/approve/)"
check "manager approves the group" 200 "$(call mgr3 POST /api/reservations/$E6_PEND/approve/ '{"force":true}')"
check "approved group is confirmed and forced" yes "$(grep -q '"status":"confirmed"' "$WORK/last" && grep -q '"forced":true' "$WORK/last" && echo yes || echo no)"
check "cancel the first reservation" 200 "$(call att POST /api/reservations/$E6_FIRST/cancel/)"
check "cancel again is idempotent" 200 "$(call att POST /api/reservations/$E6_FIRST/cancel/)"
call att GET /api/reservations/$E6_FIRST/ > /dev/null
check "only one cancelled event" 1 "$(grep -o '"kind":"cancelled"' "$WORK/last" | wc -l | tr -d ' ')"
call att GET "/api/reservations/?date=$E6_DAY" > /dev/null
check "day list shows the first shift at capacity (40/40)" yes "$(grep -Eq '"people":40,"capacity":40' "$WORK/last" && echo yes || echo no)"
check "day list shows the second shift (12 people)" yes "$(grep -Eq '"people":12,"capacity":40' "$WORK/last" && echo yes || echo no)"
check "day list has the 6 reservations" 6 "$(grep -o '"contact_phone_masked"' "$WORK/last" | wc -l | tr -d ' ')"
check "day list never exposes the raw phone" 0 "$(grep -c '11987650001' "$WORK/last")"
check "month summary for the day (52 people)" yes "$(call att GET "/api/reservations/month/?month=$E6_MONTH" > /dev/null; grep -Eq "\"date\":\"$E6_DAY\",\"people\":52" "$WORK/last" && echo yes || echo no)"
check "allowed times for the day" yes "$(call att GET "/api/reservations/times/?date=$E6_DAY" > /dev/null; grep -q '"time":"12:00"' "$WORK/last" && echo yes || echo no)"
check "beta gets 404 on alfa reservation" 404 "$(call adminB GET /api/reservations/$E6_PEND/)"
check "beta day list is empty" 0 "$(call adminB GET "/api/reservations/?date=$E6_DAY" > /dev/null; grep -c "$RUN" "$WORK/last")"
check "day list without date answers for today (restaurant time zone)" yes "$(c=$(call att GET /api/reservations/); t=$(TZ=America/Sao_Paulo date +%F); [ "$c" = 200 ] && grep -q "\"date\":\"$t\"" "$WORK/last" && echo yes || echo no)"

rm -rf "$WORK"
echo "== RESULT: $FAILS failure(s)"
exit $FAILS
