# Check your current Docker configuration
```
docker info | grep -E "Docker Root Dir|Storage Driver"
```

# Stop Docker
```
sudo systemctl stop docker
sudo systemctl stop docker.socket
```

# Configure Docker
```
sudo nano /etc/docker/daemon.json

{
    "data-root": "/mnt/nvme/dockers"
}
```


# Restart Docker
```
sudo systemctl daemon-reload
sudo systemctl start docker
```