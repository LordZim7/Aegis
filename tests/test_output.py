from aegis.interface.output import CaptureOutput, ConsoleOutput
from aegis.tools.base import ToolResult


def test_console_output_prints(capsys):
    out = ConsoleOutput()
    out.reply("hello")

    assert capsys.readouterr().out == "\nAegis > hello\n\n"


def test_capture_groups_lines_into_notice():
    out = CaptureOutput()
    out.line("Line one")
    out.line("Line two")

    events = out.drain()

    assert events == [("notice", "Line one\nLine two")]


def test_capture_reply_is_typed():
    out = CaptureOutput()
    out.reply("hi there")

    assert out.drain() == [("reply", "hi there")]


def test_capture_flushes_notice_before_reply():
    out = CaptureOutput()
    out.line("some notice")
    out.reply("the reply")

    events = out.drain()

    assert events == [
        ("notice", "some notice"),
        ("reply", "the reply"),
    ]


def test_capture_tool_and_activity():
    out = CaptureOutput()
    out.activity("Running tool: list_files")
    result = ToolResult("list_files", True, "found files")
    out.tool(result)

    events = out.drain()

    assert events[0] == ("activity", "Running tool: list_files")
    assert events[1][0] == "tool"
    assert events[1][1] is result


def test_capture_drain_clears_buffer():
    out = CaptureOutput()
    out.reply("first")

    assert len(out.drain()) == 1
    assert out.drain() == []


def test_activity_is_silent_on_console(capsys):
    out = ConsoleOutput()
    out.activity("Running tool: x")

    assert capsys.readouterr().out == ""
