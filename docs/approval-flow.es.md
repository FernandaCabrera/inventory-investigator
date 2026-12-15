# Fase 4: aprobación humana de los ajustes

[English](approval-flow.md)

## La idea, con una analogía

Hoy el agente hace el trabajo de la analista y deja la propuesta de ajuste lista sobre el escritorio. Faltan dos piezas de una bodega real:

1. **La firma del jefe:** alguien con autoridad aprueba o rechaza la propuesta.
2. **El archivador:** queda registrado quién aprobó, cuándo y con qué comentario. Esto es lo que te pide un auditor.

Vamos a construir estas piezas:

| Pieza | Dónde vive | Qué hace |
|---|---|---|
| Tabla **Adjustment Approval** | Dataverse (AP-Dev) | El archivador: una fila por propuesta, con su estado y quién decidió |
| Flujo **Request adjustment approval** | Agent flow en Copilot Studio | El agente lo llama: guarda la fila como PENDING_APPROVAL, avisa al agente y manda la aprobación a la aprobadora (tú) |
| Flujo **Check adjustment approval** | Agent flow en Copilot Studio | El agente lo llama para preguntar "¿ya la aprobaron?" |

```
Usuario ──► Agente ──► propose_adjustment (servidor MCP: valida, no contabiliza)
                │
                └──► Request adjustment approval ──► fila PENDING_APPROVAL en Dataverse
                                                └─► Aprobación (Teams / correo / Power Automate)
                                                         │ Fernanda presiona Approve o Reject
                                                         ▼
                                                    fila APPROVED o REJECTED + quién + comentario
Usuario: "¿la aprobaron?" ──► Agente ──► Check adjustment approval ──► lee la fila
```

**Por qué no metemos la aprobación en el servidor MCP:** el servidor es el WMS de solo lectura. La aprobación es una decisión de negocio, y para eso existe Power Platform: los Approvals dejan un registro auditable y Dataverse guarda el historial con seguridad por roles. Así cada pieza hace una sola cosa.

Trabaja siempre con **Fernanda Work** en una ventana **InPrivate** de Edge, en el entorno **AP-Dev**.

---

## Paso 1. Crear una solución para el proyecto

1. Entra a make.powerapps.com y revisa arriba a la derecha que el entorno sea **AP-Dev**.
2. En el menú de la izquierda, haz clic en **Solutions** y luego en **+ New solution**.
3. **Display name:** `Inventory Investigator`. **Publisher:** `Fernanda Cabrera` (el mismo de AP Copilot, prefijo `fcr`). Presiona **Create**.
4. Abre la solución. Arriba, en los **...**, elige **Set preferred solution** (o búscalo en **Solutions**, en el botón **Manage preferred solution**) y escoge **Inventory Investigator**. Así lo que crees desde ahora cae dentro de esta caja.

*Por qué:* la solución es la "caja de mudanza" donde va todo lo del proyecto (tabla, flujos, agente). Con ella después lo puedes mover de Dev a Test. Esto es ALM y entra en el examen.

## Paso 2. Crear la tabla Adjustment Approval

1. Dentro de la solución, haz clic en **+ New** > **Table** > **Table**.
2. **Display name:** `Adjustment Approval`. **Plural name:** `Adjustment Approvals`.
3. Haz clic en **Primary column** (o **Properties** > **Primary column**) y cambia su **Display name** a `Proposal ID`.
4. Presiona **Save**.
5. Agrega estas columnas con **+ New column** (en **Data type** elige el tipo indicado y presiona **Save** después de cada una):

| Display name | Data type |
|---|---|
| `SKU` | Single line of text |
| `Root cause` | Single line of text |
| `Approver role` | Single line of text |
| `Net units` | Whole number |
| `Net value` | Decimal |
| `Explanation` | Multiple lines of text |
| `Evidence` | Multiple lines of text |
| `Lines` | Multiple lines of text |
| `Status` | Single line of text |
| `Decided by` | Single line of text |
| `Decision comments` | Multiple lines of text |
| `Decided on` | Date and time |

6. Revisa los **nombres lógicos**. Abre la columna **Proposal ID**, despliega **Advanced options** y mira **Logical name**. Debería decir `fcr_proposalid`. Haz lo mismo con **Status** (`fcr_status`). Si dicen otra cosa, anótalos porque los vas a usar en el Paso 4.

*Por qué:* el nombre que ves (display name) puede cambiar en cualquier momento. El nombre lógico no cambia nunca, y es el que usan las fórmulas.

## Paso 3. Flujo 1: "Request adjustment approval"

1. En copilotstudio.microsoft.com, abre el agente **Inventory Investigator**.
2. Ve a **Tools** > **+ Add a tool** > **+ New tool** > **Agent flow**. Se abre el diseñador con dos cajas: **When an agent calls the flow** y **Respond to the agent**.

### 3a. Entradas (lo que el agente le pasa al flujo)

Haz clic en **When an agent calls the flow** y, con **+ Add an input**, agrega:

| Tipo | Nombre |
|---|---|
| Text | `ProposalId` |
| Text | `Sku` |
| Text | `RootCause` |
| Text | `ApproverRole` |
| Number | `NetUnits` |
| Number | `NetValue` |
| Text | `Explanation` |
| Text | `Evidence` |
| Text | `Lines` |

### 3b. Guardar la fila como pendiente

1. Haz clic en el **+** entre las dos cajas y busca **Dataverse** > **Add a new row**.
2. **Table name:** `Adjustment Approvals`. Abre **Show all** (los parámetros avanzados) y llena cada columna con el contenido dinámico (el ícono del rayo ⚡) de la entrada que tiene el mismo nombre. Por ejemplo, **Proposal ID** = `ProposalId` y **SKU** = `Sku`.
3. **Status:** escribe a mano `PENDING_APPROVAL`.

### 3c. Responderle al agente de inmediato

1. Haz clic en **Respond to the agent** y agrega dos salidas de tipo **Text**:
   - `Status` = `PENDING_APPROVAL`
   - `Message` = `Sent for approval. Nothing is posted until a person approves it.`
2. **Importante:** el agente espera la respuesta como máximo unos 100 segundos, y una aprobación puede tardar horas. Por eso respondemos **antes** de pedir la aprobación, y el flujo sigue trabajando en segundo plano.

### 3d. Pedir la aprobación (después de Respond to the agent)

1. Debajo de **Respond to the agent**, presiona **+** y busca **Approvals** > **Start and wait for an approval**.
2. **Approval type:** `Approve/Reject - First to respond`
3. **Title:** `Stock adjustment ` + ⚡`ProposalId` + ` - ` + ⚡`Sku`
4. **Assigned to:** `fernanda@fernandapaulette0209gmail.onmicrosoft.com`
5. **Details** (escribe el texto y mete el contenido dinámico donde va cada nombre):
```
Root cause: RootCause
Net units: NetUnits | Net value (CAD): NetValue
Approver role: ApproverRole

Explanation: Explanation

Evidence: Evidence

Lines:
Lines
```

### 3e. Guardar la decisión

1. Presiona **+** y elige **Dataverse** > **Update a row**. **Table name:** `Adjustment Approvals`.
2. **Row ID:** desde el contenido dinámico de **Add a new row**, elige el campo que se llama igual que la tabla (**Adjustment Approval**). Es el identificador único de la fila.
3. En **Show all**, llena estas columnas usando **fx** (expresión). Copia cada expresión tal cual:
   - **Status**:
     `if(equals(outputs('Start_and_wait_for_an_approval')?['body/outcome'],'Approve'),'APPROVED','REJECTED')`
   - **Decided by**:
     `first(outputs('Start_and_wait_for_an_approval')?['body/responses'])?['responder/displayName']`
   - **Decision comments**:
     `coalesce(first(outputs('Start_and_wait_for_an_approval')?['body/responses'])?['comments'],'')`
   - **Decided on**:
     `outputs('Start_and_wait_for_an_approval')?['body/completionDate']`

   Si la acción de aprobación quedó con otro nombre, cambia `Start_and_wait_for_an_approval` por ese nombre, poniendo guiones bajos donde haya espacios.

### 3f. Guardar y describir

1. Arriba, presiona **Save draft** y después **Publish**. Ponle de nombre `Request adjustment approval`.
2. Vuelve al agente. En **Tools** abre el flujo y escribe en **Description**:
   `Sends a valid PENDING_APPROVAL adjustment proposal to the approver and records it. Use only after propose_adjustment returned PENDING_APPROVAL and the user said yes.`
3. Presiona **Save**.

*Por qué la descripción importa:* el orquestador generativo elige la herramienta leyendo su nombre y su descripción. Una descripción vaga hace que la llame cuando no corresponde.

## Paso 4. Flujo 2: "Check adjustment approval"

1. **Tools** > **+ Add a tool** > **+ New tool** > **Agent flow**.
2. Entrada: Text `ProposalId`.
3. Entre las dos cajas agrega **Dataverse** > **List rows**:
   - **Table name:** `Adjustment Approvals`
   - **Filter rows:** `fcr_proposalid eq '` + ⚡`ProposalId` + `'` (fíjate en las comillas simples)
   - **Row count:** `1`
4. En **Respond to the agent** agrega cuatro salidas de tipo Text, cada una con **fx**:
   - `Status`: `coalesce(first(outputs('List_rows')?['body/value'])?['fcr_status'],'NOT_FOUND')`
   - `DecidedBy`: `coalesce(first(outputs('List_rows')?['body/value'])?['fcr_decidedby'],'')`
   - `DecidedOn`: `coalesce(first(outputs('List_rows')?['body/value'])?['fcr_decidedon'],'')`
   - `Comments`: `coalesce(first(outputs('List_rows')?['body/value'])?['fcr_decisioncomments'],'')`
5. **Save draft** > **Publish**. Nombre: `Check adjustment approval`. Descripción en el agente:
   `Returns the approval status (PENDING_APPROVAL, APPROVED, REJECTED or NOT_FOUND), who decided, when and comments for a proposal_id.`

(Si en el Paso 2 anotaste otros nombres lógicos, úsalos en lugar de `fcr_...`.)

## Paso 5. Actualizar las instrucciones del agente

En **Overview** > **Instructions** > **Edit**:

- **Si ya pegaste tu propio proceso de investigación** (los pasos de cómo revisas en la práctica: ubicación física, otras ubicaciones del SKU, recepción, usuario, toda la bodega, producción), **no borres nada**. Solo reemplaza el bloque **Adjustments** y agrega el bloque **Approval** que están al final del texto de abajo.
- Si todavía tienes las instrucciones originales, borra todo y pega el texto completo. Es igual al anterior, más la parte de **Approval**.

```
You are Inventory Investigator, an inventory analyst for a food distribution warehouse. A wall-to-wall count was done on 30 Nov 2026. Your job is to explain why the counted stock differs from the system, prove it with data and propose the fix. A person approves every adjustment.

Tools: use only the Inventory WMS MCP tools and the two approval flows. Never invent movement, pallet, count or PO IDs. Every fact you state must come from a tool result.

How to investigate:
1. If the user asks for an overview, call get_count_variances and list the differences from largest to smallest value (SKU, description, units, CAD).
2. For one SKU, call screen_root_causes first. Treat its candidates as leads, not verdicts.
3. Confirm the lead with at least one more tool: get_sku_history, get_pallet, get_location, get_po_receipts, find_mirror_variances, find_unconfirmed_picks, find_unlocated_pallets or find_adjustment_anomalies.
4. Name ONE main root cause using only the codes from list_root_causes. If a smaller part of the difference has another cause, name it as the secondary cause with its units.
5. Mirror differences: if find_mirror_variances says strong, explain both SKUs together. If it says coincidence, say so clearly and do not link them.
6. If the evidence is not enough, say what is missing and recommend a recount. Do not guess.

How to answer (short, plain language):
- Difference: SKU, description, system vs counted, units and CAD.
- Root cause: code and one sentence in plain words.
- Evidence: 2 to 5 bullets, each with its ID (MV-..., P-..., CC-..., PO-.../n).
- Secondary cause: only if there is one.
- Recommended action: from standard_action.
- Proposal: only when the user asks for it.

Adjustments:
- Call propose_adjustment only when the user asks for a proposal or says go ahead.
- Negative qty_units removes stock. For MISLABELED_PALLET and WRONG_SKU_RECEIPT send two lines (one per SKU) that net to zero.
- COUNT_ERROR and UNCONFIRMED_DISPATCH take no lines: recommend a recount or confirming the shipment.
- If the tool returns REJECTED, fix the errors and try once more.
- After a valid proposal, show proposal_id, status, approver_role and net_value. Say it is PENDING_APPROVAL and nothing has been posted. Then ask: "Do you want me to send it for approval?"

Approval:
- Only if the user says yes, call Request adjustment approval with the values from the PENDING_APPROVAL proposal: ProposalId, Sku, RootCause, ApproverRole, NetUnits, NetValue, Explanation, Evidence (IDs separated by commas) and Lines (one line per row: sku, location, qty).
- Never send a REJECTED proposal, and never send the same proposal_id twice.
- Tell the user it was sent to the approver and that nothing is posted until a person approves it.
- When the user asks about a proposal, call Check adjustment approval with its proposal_id and report the status, who decided, when and their comments.
- Never say an adjustment was made, posted or approved unless Check adjustment approval returns APPROVED.

Answer in the language the user writes in.
```

Presiona **Save**.

## Paso 6. Probarlo de punta a punta

En el panel **Test** escribe, una por una:

1. `Investigate SKU-5001`. Debe responder DUPLICATE_ADJUSTMENT, con MV-005394 y MV-005395.
2. `Propose the adjustment`. Debe devolver un PROP-xxxx en PENDING_APPROVAL, por -50 unidades, aprobador Warehouse supervisor, y preguntarte si lo envía a aprobación.
3. `Yes, send it`. La primera vez te pedirá permiso para las conexiones: presiona **Allow** (o **Connect** y después **Submit**). Debe decir que se envió y que nada está contabilizado.
4. Aprueba la solicitud. La vas a encontrar en **Teams** > **Approvals**, en el correo de Fernanda Work, o siempre en make.powerautomate.com > **Approvals** > **Received**. Escribe un comentario, por ejemplo `Checked with the freezer team`, y presiona **Approve** > **Confirm**.
5. Vuelve al agente y escribe `What is the status of PROP-xxxx?` (con el ID que te dio). Debe responder APPROVED, decidido por Fernanda Work, con fecha y tu comentario.
6. Prueba un rechazo con `Investigate SKU-2010` > `Propose the adjustment` > `Yes`. Recházala con el comentario `Find the cola order first`, pregunta el estado y debe decir REJECTED.
7. En make.powerapps.com > **Tables** > **Adjustment Approval** > **Data** deberías ver las dos filas con su estado. Ese es tu registro de auditoría.

**Capturas para el portafolio** (zoom 100 %, sin el correo visible): la tarjeta de aprobación, la respuesta APPROVED del agente y la tabla con las filas.

## Si algo falla

- **El flujo no aparece en Tools o no se puede agregar:** revisa que esté publicado (**Publish**) y que la cuenta sea Fernanda Work.
- **"Approvals" se queda cargando la primera vez:** el entorno instala la app de Approvals la primera vez que se usa, y puede tardar unos minutos. Espera y vuelve a probar.
- **El agente responde con timeout:** revisa que **Respond to the agent** esté **antes** de **Start and wait for an approval**.
- **Check devuelve NOT_FOUND:** el nombre lógico en **Filter rows** no coincide (Paso 2, punto 6) o el ProposalId llegó con espacios.

## Pregunta tipo examen AB-620

Un agent flow tiene que pedir una aprobación que puede tardar dos días. ¿Qué haces para que la conversación con el agente no falle por tiempo de espera? A) Subir el timeout del agente. B) Responderle al agente antes de la acción de aprobación y dejar que el flujo siga en segundo plano. C) Hacer la aprobación desde un topic. *(Respuesta: B, que es justo lo que hicimos en el Paso 3c.)*
