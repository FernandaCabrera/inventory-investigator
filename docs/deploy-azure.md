# Deploy the MCP server to Azure Container Apps

The CI workflow builds the image and publishes it to GitHub Container Registry:
`ghcr.io/fernandacabrera/inventory-investigator-mcp:latest`. Azure Container Apps pulls that public image,
so no Azure Container Registry is needed.

**Cost:** the app runs on the Consumption plan with `min-replicas 0`. When nobody calls it, it scales
to zero and uses no compute. Each subscription gets a monthly free grant of 180,000 vCPU-seconds,
360,000 GiB-seconds and 2 million requests, which is far more than this demo needs. Logs are turned
off (`--logs-destination none`) so there is no Log Analytics workspace to pay for.

## 1. Open Cloud Shell

Azure portal → **Cloud Shell** icon in the top bar → **Bash** → **No storage account required** →
pick your subscription → **Apply**.

## 2. Create the app

If the AP Copilot server already runs in `env-ap-copilot`, you can reuse that environment instead:
set `RG=rg-ap-copilot` and `ENV=env-ap-copilot` and skip the `az group create` and `az containerapp env create` lines.

```bash
az extension add --name containerapp --upgrade --yes
az provider register --namespace Microsoft.App --wait

RG=rg-inventory-investigator
LOCATION=canadacentral
ENV=env-inventory-investigator
APP=inv-investigator-mcp
IMAGE=ghcr.io/fernandacabrera/inventory-investigator-mcp:latest
API_KEY=$(openssl rand -hex 24)

az group create --name $RG --location $LOCATION

az containerapp env create --name $ENV --resource-group $RG --location $LOCATION \
  --logs-destination none

az containerapp create --name $APP --resource-group $RG --environment $ENV \
  --image $IMAGE --target-port 8000 --ingress external \
  --cpu 0.25 --memory 0.5Gi --min-replicas 0 --max-replicas 1 \
  --secrets inv-api-key=$API_KEY --env-vars INV_API_KEY=secretref:inv-api-key
```

## 3. Get the URL and the key

```bash
FQDN=$(az containerapp show --name $APP --resource-group $RG \
  --query properties.configuration.ingress.fqdn --output tsv)
echo "MCP URL: https://$FQDN/mcp"
echo "API key: $API_KEY"
curl https://$FQDN/health        # {"status":"ok"}
```

The first request after a quiet period can take 10 to 30 seconds while a replica starts.

## 4. Connect it in Copilot Studio

Agent → **Tools** → **Add a tool** → **New tool** → **Model Context Protocol**:

- Server URL: `https://<FQDN>/mcp`
- Authentication: **API key**, type **Header**, header name `x-api-key`
- When you create the connection, paste the API key.

## Update to a new image

Every push to `main` publishes a new image tagged `latest` and `sha-<commit>`. To roll out a specific build:

```bash
az containerapp update --name $APP --resource-group $RG \
  --image ghcr.io/fernandacabrera/inventory-investigator-mcp:sha-<commit>
```

## Show the key again or rotate it

```bash
az containerapp secret show --name $APP --resource-group $RG --secret-name inv-api-key --query value -o tsv
az containerapp secret set  --name $APP --resource-group $RG --secrets inv-api-key=$(openssl rand -hex 24)
az containerapp revision restart --name $APP --resource-group $RG \
  --revision $(az containerapp show -n $APP -g $RG --query properties.latestRevisionName -o tsv)
```

## Delete everything

```bash
az group delete --name rg-inventory-investigator --yes --no-wait
```
