"""Read-only MCP handshake/inventory/status check. Never captures or sends input."""
import asyncio
import json
from pathlib import Path
import sys
from pilot_profile import selected

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    bridge = Path(__file__).with_name('bridge.py')
    pilot = selected(bridge.resolve().parent)
    params = StdioServerParameters(command=sys.executable, args=['-B', str(bridge)] + (pilot.args if pilot else []))
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            inventory = await session.list_tools()
            names = sorted(tool.name for tool in inventory.tools)
            expected = ['advance', 'click', 'focus', 'hover', 'key', 'observe', 'observe_text', 'recover_input', 'scroll', 'status']
            if pilot:
                expected = sorted(expected + ['read_journal', 'write_journal', 'journal_photo'])
            if names != expected:
                raise RuntimeError(f'Unexpected exposed tools: {names!r}')
            result = await session.call_tool('status', {})
            if result.isError:
                raise RuntimeError(f'Status tool returned an error: {result.content!r}')
            print(json.dumps({
                'mcp_handshake': 'PASS',
                'tool_inventory': names,
                'status': [item.text for item in result.content if item.type == 'text'],
                'screenshots_requested': 0,
                'inputs_requested': 0,
                'model_calls': 0,
            }, indent=2))


if __name__ == '__main__':
    asyncio.run(main())
