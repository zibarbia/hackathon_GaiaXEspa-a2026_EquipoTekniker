from eunomia.ext import catalog, log


# Provider-specific datasets
DATASETS = {

    "aemet": {
        "title": "AEMET Weather Observations",
        "description": (
            "Simulated weather observations, including "
            "temperature, humidity, wind and fire risk."
        ),
        "url": (
            "http://host.docker.internal:1510/weather.json"
        )
    },

    "ume": {
        "title": "UME Wildfire Incidents",
        "description": (
            "Simulated wildfire incidents, affected areas, "
            "severity and deployed emergency resources."
        ),
        "url": (
            "http://host.docker.internal:1511/wildfires.json"
        )
    }

}


def publish(agent):

    config = DATASETS[agent.name]

    cat = catalog.Catalog(agent.url)

    # Avoid creating duplicate datasets
    for existing in cat.datasets():

        if existing.get("dctTitle") == config["title"]:

            log.ok(
                f"Dataset already exists in {agent.name}"
            )

            return 0


    # 1. Create dataset

    dataset = {
        "catalogId": cat.main_catalog_id(),
        "dctTitle": config["title"],
        "dctDescription": config["description"]
    }

    dataset_id = cat.post(
        "/catalog-agent/datasets",
        dataset
    )["id"]

    log.ok(f"Dataset created: {dataset_id}")


    # 2. Create HTTP_PULL distribution

    distribution = {
        "datasetId": dataset_id,
        "dcatAccessService": cat.main_data_service_id(),
        "dctTitle": config["title"] + " - HTTP Pull",
        "dctDescription": "JSON data available on demand",
        "dctFormats": "HTTP_PULL"
    }

    distribution_id = cat.post(
        "/catalog-agent/distributions",
        distribution
    )["id"]

    log.ok(
        f"Distribution created: {distribution_id}"
    )


    # 3. Create ODRL policy

    policy = {
        "entityId": dataset_id,
        "entityType": "Dataset",
        "description": (
            "Usage permitted for admitted data space participants"
        ),
        "odrlOffer": {
            "permission": [
                {
                    "action": "use",
                    "constraint": []
                }
            ],
            "obligation": [],
            "prohibition": []
        }
    }

    cat.post(
        "/catalog-agent/odrl-policies",
        policy
    )

    log.ok("ODRL policy created")


    # 4. Create or reuse an HTTP connector template

    template_payload = {

        "authentication": {
            "type": "NO_AUTH"
        },

        "interaction": {

            "mode": "PULL",

            "dataAccess": {
                "protocol": "HTTP",
                "urlTemplate": "{{__ACCESS_URL__}}",
                "method": "{{__ACCESS_METHODS__}}",
                "headers": "{{__ACCESS_HEADERS__}}"
            }
        },

        "parameters": [
            {
                "paramType": "STRING",
                "name": "ACCESS_URL",
                "title": "Backend URL",
                "required": True
            },
            {
                "paramType": "VEC<STRING>",
                "name": "ACCESS_METHODS",
                "title": "HTTP Methods",
                "required": True
            },
            {
                "paramType": "MAP<STRING,STRING>",
                "name": "ACCESS_HEADERS",
                "title": "HTTP Headers",
                "required": True
            }
        ]
    }

    template = cat.template(template_payload)

    log.ok("Connector template ready")


    # 5. Create connector instance

    connector = {

        "templateName": template["name"],
        "templateVersion": template["version"],
        "distributionId": distribution_id,

        "metadata": {
            "description": config["description"],
            "ownerId": agent.name.upper()
        },

        "dryRun": False,

        "parameters": {
            "ACCESS_URL": config["url"],
            "ACCESS_METHODS": ["GET"],
            "ACCESS_HEADERS": {
                "Accept": "application/json"
            }
        }
    }

    cat.post(
        "/connector/instances",
        connector
    )

    log.ok("Connector instance created")

    log.ok(
        f"Dataset successfully published in {agent.name}"
    )

    return 0