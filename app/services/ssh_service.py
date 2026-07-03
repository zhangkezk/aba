"""SSH connection manager with concurrency control."""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine

import asyncssh

from app.config import config

logger = logging.getLogger(__name__)


@dataclass
class SSHResult:
    """Result from running a command on a single server."""
    server_id: int
    success: bool
    data: Any = None
    error: str = ""


@dataclass
class DetectionResult:
    """Result of the two-step detection on a single server."""
    server_id: int
    server_name: str
    server_ip: str
    success: bool
    matched_files: list[str] = field(default_factory=list)
    no_matches: bool = False
    last10_output: str = ""
    error: str = ""


class SSHManager:
    """Manages concurrent SSH connections with a semaphore."""

    def __init__(self, concurrency: int = 4):
        self.semaphore = asyncio.Semaphore(concurrency)
        self._concurrency = concurrency

    async def execute_command(
        self,
        host: str,
        username: str,
        password: str,
        command: str,
        timeout: int = config.SSH_COMMAND_TIMEOUT,
    ) -> SSHResult:
        """Execute a single command on a remote host."""
        result = SSHResult(server_id=0, success=False)

        async with self.semaphore:
            try:
                async with asyncssh.connect(
                    host=host,
                    username=username,
                    password=password,
                    known_hosts=None,
                    connect_timeout=config.SSH_TIMEOUT,
                ) as conn:
                    proc = await conn.create_process(command)
                    stdout, stderr = await asyncio.wait_for(
                        proc.communicate(), timeout=timeout
                    )
                    if proc.exit_status != 0 and stderr:
                        result.error = stderr.strip()
                    result.data = stdout.strip()
                    result.success = True
            except (asyncssh.PermissionDenied, asyncssh.PasswordChangeRequired,
                    asyncssh.IllegalUserName):
                result.error = "SSH 认证失败，请检查用户名和密码"
            except asyncssh.TimeoutError:
                result.error = f"SSH 操作超时（{timeout}秒）"
            except asyncssh.ProcessError as e:
                result.error = f"远程命令执行失败: {e}"
            except asyncssh.ChannelOpenError as e:
                result.error = f"SSH 通道打开失败: {e}"
            except asyncssh.DisconnectError as e:
                result.error = f"SSH 连接断开: {e}"
            except OSError as e:
                result.error = f"网络错误: {e}"
            except Exception as e:
                result.error = f"未知错误: {e}"

        return result

    async def query_servers(
        self,
        servers: list[dict],
        command_builder: Callable[[dict], str],
        result_processor: Callable[[dict, SSHResult], Coroutine[Any, Any, Any]],
    ) -> list[Any]:
        """Query multiple servers concurrently.

        Args:
            servers: List of server dicts from the database.
            command_builder: Function that takes a server dict and returns an SSH command string.
            result_processor: Async function that takes (server_dict, SSHResult) and returns a processed result.

        Returns:
            List of processed results, one per server.
        """
        semaphore = self.semaphore

        async def query_one(server: dict) -> Any:
            async with semaphore:
                cmd = command_builder(server)
                ssh_result = await self.execute_command(
                    host=server["ip"],
                    username=server["username"],
                    password=server["password"],
                    command=cmd,
                )
                return await result_processor(server, ssh_result)

        tasks = [query_one(s) for s in servers]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Handle unexpected exceptions from gather
        processed = []
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                processed.append(
                    DetectionResult(
                        server_id=servers[i]["id"],
                        server_name=servers[i]["name"],
                        server_ip=servers[i]["ip"],
                        success=False,
                        error=f"内部错误: {r}",
                    )
                )
            else:
                processed.append(r)

        return processed


# Singleton
ssh_manager = SSHManager(concurrency=config.MAX_QUERY_CONCURRENCY)