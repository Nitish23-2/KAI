from typing import Any

from pydantic import BaseModel, Field

from kai.tools.builtin import StrictArguments
from kai.tools.registry import (
    ApprovalPolicy,
    ToolDefinition,
    ToolRegistry,
    ToolRisk,
)
from kai.windows.applications import launch_application
from kai.windows.config import WindowsConfig
from kai.windows.files import (
    copy_file,
    create_file,
    create_folder,
    list_directory,
    move_file,
    open_file,
    read_text_file,
    rename_file,
)


class LaunchApplicationArguments(StrictArguments):
    application_id: str = Field(min_length=1, max_length=32)


class RootRelativePathArguments(StrictArguments):
    root_id: str = Field(min_length=1, max_length=32)
    relative_path: str = Field(max_length=1024)


class ListDirectoryArguments(StrictArguments):
    root_id: str = Field(min_length=1, max_length=32)
    relative_path: str = Field(default="", max_length=1024)
    limit: int = Field(default=50, ge=1, le=200)


class ReadTextFileArguments(RootRelativePathArguments):
    max_chars: int = Field(default=20_000, ge=1, le=50_000)


class TransferFileArguments(StrictArguments):
    root_id: str = Field(min_length=1, max_length=32)
    source_relative_path: str = Field(min_length=1, max_length=1024)
    destination_relative_path: str = Field(min_length=1, max_length=1024)


class RenameFileArguments(StrictArguments):
    root_id: str = Field(min_length=1, max_length=32)
    source_relative_path: str = Field(min_length=1, max_length=1024)
    new_name: str = Field(min_length=1, max_length=255)


def register_windows_tools(
    registry: ToolRegistry, config: WindowsConfig
) -> None:
    """Register allowlisted Windows application and scoped file tools."""
    app_names = ", ".join(sorted(config.applications)) or "none"
    root_names = ", ".join(sorted(config.roots)) or "none"

    if config.applications:
        def handle_launch_application(arguments: BaseModel) -> dict[str, Any]:
            assert isinstance(arguments, LaunchApplicationArguments)
            return launch_application(config, arguments.application_id)

        registry.register(
            ToolDefinition(
                name="launch_application",
                description=(
                    "Launch an allowlisted Windows application by alias. "
                    f"Available applications: {app_names}. User must approve."
                ),
                arguments_model=LaunchApplicationArguments,
                handler=handle_launch_application,
                risk=ToolRisk.MODERATE,
                approval_policy=ApprovalPolicy.ALWAYS,
                timeout_seconds=10.0,
            )
        )

    if not config.roots:
        return

    def handle_list_directory(arguments: BaseModel) -> dict[str, Any]:
        assert isinstance(arguments, ListDirectoryArguments)
        return list_directory(
            config,
            arguments.root_id,
            arguments.relative_path,
            arguments.limit,
        )

    def handle_read_text_file(arguments: BaseModel) -> dict[str, Any]:
        assert isinstance(arguments, ReadTextFileArguments)
        return read_text_file(
            config,
            arguments.root_id,
            arguments.relative_path,
            arguments.max_chars,
        )

    def handle_create_file(arguments: BaseModel) -> dict[str, Any]:
        assert isinstance(arguments, RootRelativePathArguments)
        return create_file(config, arguments.root_id, arguments.relative_path)

    def handle_create_folder(arguments: BaseModel) -> dict[str, Any]:
        assert isinstance(arguments, RootRelativePathArguments)
        return create_folder(config, arguments.root_id, arguments.relative_path)

    def handle_open_file(arguments: BaseModel) -> dict[str, Any]:
        assert isinstance(arguments, RootRelativePathArguments)
        return open_file(config, arguments.root_id, arguments.relative_path)

    def handle_copy_file(arguments: BaseModel) -> dict[str, Any]:
        assert isinstance(arguments, TransferFileArguments)
        return copy_file(
            config,
            arguments.root_id,
            arguments.source_relative_path,
            arguments.destination_relative_path,
        )

    def handle_move_file(arguments: BaseModel) -> dict[str, Any]:
        assert isinstance(arguments, TransferFileArguments)
        return move_file(
            config,
            arguments.root_id,
            arguments.source_relative_path,
            arguments.destination_relative_path,
        )

    def handle_rename_file(arguments: BaseModel) -> dict[str, Any]:
        assert isinstance(arguments, RenameFileArguments)
        return rename_file(
            config,
            arguments.root_id,
            arguments.source_relative_path,
            arguments.new_name,
        )

    registry.register(
        ToolDefinition(
            name="list_directory",
            description=(
                "List immediate files and folders in an approved root "
                f"directory. Available roots: {root_names}."
            ),
            arguments_model=ListDirectoryArguments,
            handler=handle_list_directory,
            risk=ToolRisk.READ_ONLY,
            approval_policy=ApprovalPolicy.NEVER,
            timeout_seconds=10.0,
        )
    )
    registry.register(
        ToolDefinition(
            name="read_text_file",
            description=(
                "Read bounded UTF-8 text from an existing file inside an "
                f"approved root. Available roots: {root_names}."
            ),
            arguments_model=ReadTextFileArguments,
            handler=handle_read_text_file,
            risk=ToolRisk.READ_ONLY,
            approval_policy=ApprovalPolicy.NEVER,
            timeout_seconds=10.0,
        )
    )
    registry.register(
        ToolDefinition(
            name="create_file",
            description=(
                "Create a new empty file inside an approved root without "
                f"overwriting. Available roots: {root_names}. User must approve."
            ),
            arguments_model=RootRelativePathArguments,
            handler=handle_create_file,
            risk=ToolRisk.HIGH,
            approval_policy=ApprovalPolicy.ALWAYS,
            timeout_seconds=10.0,
        )
    )
    registry.register(
        ToolDefinition(
            name="create_folder",
            description=(
                "Create a new folder inside an approved root. Available roots: "
                f"{root_names}. User must approve."
            ),
            arguments_model=RootRelativePathArguments,
            handler=handle_create_folder,
            risk=ToolRisk.HIGH,
            approval_policy=ApprovalPolicy.ALWAYS,
            timeout_seconds=10.0,
        )
    )
    registry.register(
        ToolDefinition(
            name="open_file",
            description=(
                "Open an existing file inside an approved root using its "
                f"Windows file association. Available roots: {root_names}. "
                "User must approve."
            ),
            arguments_model=RootRelativePathArguments,
            handler=handle_open_file,
            risk=ToolRisk.HIGH,
            approval_policy=ApprovalPolicy.ALWAYS,
            timeout_seconds=10.0,
        )
    )
    registry.register(
        ToolDefinition(
            name="copy_file",
            description=(
                "Copy a file within an approved root without overwriting. "
                f"Available roots: {root_names}. User must approve."
            ),
            arguments_model=TransferFileArguments,
            handler=handle_copy_file,
            risk=ToolRisk.HIGH,
            approval_policy=ApprovalPolicy.ALWAYS,
            timeout_seconds=60.0,
        )
    )
    registry.register(
        ToolDefinition(
            name="move_file",
            description=(
                "Move a file within an approved root without overwriting. "
                f"Available roots: {root_names}. User must approve."
            ),
            arguments_model=TransferFileArguments,
            handler=handle_move_file,
            risk=ToolRisk.HIGH,
            approval_policy=ApprovalPolicy.ALWAYS,
            timeout_seconds=30.0,
        )
    )
    registry.register(
        ToolDefinition(
            name="rename_file",
            description=(
                "Rename a file in-place within an approved root without "
                f"overwriting. Available roots: {root_names}. User must approve."
            ),
            arguments_model=RenameFileArguments,
            handler=handle_rename_file,
            risk=ToolRisk.HIGH,
            approval_policy=ApprovalPolicy.ALWAYS,
            timeout_seconds=10.0,
        )
    )
