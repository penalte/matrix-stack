"""Let the pinned lk-jwt-service make server-side requests to direct addresses.

Upstream derives every server-side address from public URLs. This build adds
two optional variables:

* LIVEKIT_ROOM_SERVICE_URL: LiveKit's RoomService API inside the container,
  while clients keep receiving the public LIVEKIT_URL.
* LIVEKIT_LOCAL_FEDERATION_URL: the homeserver's federation API, used to
  verify OpenID tokens from its own users without federation discovery.

The build stops if the upstream source no longer matches, so a version bump
cannot silently drop the change. Remove this patch once upstream offers both.
"""

from pathlib import Path


def replace(path, upstream, replacement):
    source = path.read_text()
    if source.count(upstream) != 1:
        raise SystemExit(f"lk-jwt-service source no longer matches the patch for {path}")
    path.write_text(source.replace(upstream, replacement))


helper = Path("src/helper.rs")
replace(
    helper,
    """    federation_client: Option<FederationClient>,
}

impl RealDeps {""",
    """    federation_client: Option<FederationClient>,
    room_service_url: Option<String>,
    local_federation: Option<(String, FederationTarget)>,
}

impl RealDeps {""",
)
replace(
    helper,
    """            federation_client: Some(FederationClient::new(skip_verify_tls)?),
        })
    }
}

impl Deps for RealDeps {""",
    """            federation_client: Some(FederationClient::new(skip_verify_tls)?),
            ..Default::default()
        })
    }

    pub fn with_local_endpoints(mut self, server_name: &str) -> Result<Self, String> {
        fn endpoint(variable: &str) -> Result<Option<String>, String> {
            let Ok(value) = std::env::var(variable) else { return Ok(None) };
            if value.is_empty() {
                return Ok(None);
            }
            let url = url::Url::parse(&value).map_err(|_| format!("{variable} needs an HTTP URL"))?;
            if !matches!(url.scheme(), "http" | "https") || url.host_str().is_none()
                || !url.username().is_empty() || url.password().is_some()
                || url.query().is_some() || url.fragment().is_some()
            {
                return Err(format!("{variable} needs an HTTP URL without credentials or a query"));
            }
            Ok(Some(url.as_str().trim_end_matches('/').to_owned()))
        }

        self.room_service_url = endpoint("LIVEKIT_ROOM_SERVICE_URL")?;
        if let Some(base_url) = endpoint("LIVEKIT_LOCAL_FEDERATION_URL")? {
            let client = reqwest::Client::builder().no_proxy().build().map_err(|err| err.to_string())?;
            self.local_federation = Some((server_name.to_owned(), FederationTarget { base_url, client }));
        }
        Ok(self)
    }
}

#[async_trait]
impl Deps for RealDeps {
    fn new_room_service_client(
        &self,
        url: &str,
        key: &str,
        secret: &str,
    ) -> Arc<dyn RoomServiceClient> {
        Arc::new(LiveKitRoomServiceClient::new(
            self.room_service_url.as_deref().unwrap_or(url),
            key,
            secret,
            self.skip_verify_tls(),
        ))
    }

    async fn resolve_ss_api_url(&self, server_name: &str) -> Result<FederationTarget, String> {
        if let Some((name, target)) = &self.local_federation {
            if name == server_name {
                return Ok(target.clone());
            }
        }
        match self.federation_client() {
            Some(federation) => federation.resolve(server_name).await,
            None => Err("federation resolution is not configured".into()),
        }
    }
""",
)
replace(
    Path("src/main.rs"),
    "    let deps = match RealDeps::new(config.skip_verify_tls) {",
    """    let deps = match RealDeps::new(config.skip_verify_tls)
        .and_then(|deps| deps.with_local_endpoints(&config.app_service_config.hs_server_name)) {
""".rstrip(),
)
