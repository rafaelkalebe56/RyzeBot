import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
import discord
import cleanup


class CleanupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.service = cleanup.Cleanup(NS(), Path(self.tmp.name))
        self.perms = NS(view_channel=True, read_message_history=True, manage_messages=True, send_messages=True, attach_files=True)
        self.record = NS(id=123, edit=AsyncMock(), jump_url='https://discord.com/channels/1/2/123')
        self.logs = NS(permissions_for=lambda _: self.perms, send=AsyncMock(return_value=self.record))
        self.guild = NS(me=NS(), get_channel=lambda _: self.logs, filesize_limit=1000000)
        self.messages = [NS(id=n, author=NS(id=n % 2), delete=AsyncMock()) for n in range(8,0,-1)]
        self.history_args = None
        async def history(**kwargs):
            self.history_args = kwargs
            for m in self.messages[:kwargs['limit']]:
                yield m
        self.channel = NS(id=555, name='geral', guild=self.guild, permissions_for=lambda _: self.perms, history=history)
        self.i = NS(id=999, channel=self.channel, guild=self.guild, guild_id=cleanup.c.GUILD_ID,
                    user=NS(id=1462597159433277627, display_name='Rafa'),
                    response=NS(is_done=lambda: True), edit_original_response=AsyncMock())
        self.mock_render = patch('cleanup.render', side_effect=lambda ch,a,msgs,states: str(states))
        self.mock_render.start()

    async def asyncTearDown(self):
        self.mock_render.stop()
        self.tmp.cleanup()

    async def test_archive_before_delete_and_member_quantity(self):
        async def delete(**kwargs):
            self.logs.send.assert_awaited_once()
            self.assertTrue((self.service.folder / 'limpeza-999.html').exists())
        for m in self.messages:
            m.delete.side_effect = delete
        await self.service.execute(self.i, 2, NS(id=1))
        self.assertEqual([m.id for m in self.messages if m.delete.await_count], [7,5])
        self.assertEqual(self.history_args['limit'], 1000)
        self.assertEqual(self.history_args['before'].id, 999)
        self.assertIn('Apagadas:** 2', str(self.i.edit_original_response.call_args.kwargs['view'].to_components()))

    async def test_log_failure_prevents_deletion(self):
        self.logs.send.side_effect = RuntimeError('offline')
        with self.assertRaises(RuntimeError):
            await self.service.execute(self.i, 2, None)
        for m in self.messages:
            m.delete.assert_not_awaited()

    async def test_partial_failure_count_and_checkpoint(self):
        self.messages[1].delete.side_effect = discord.Forbidden(NS(status=403, reason='Forbidden'), 'No access')
        await self.service.execute(self.i, 3, None)
        states = (self.service.folder / 'limpeza-999.json').read_text()
        self.assertIn('"8": "deleted"', states)
        self.assertIn('"7": "failed"', states)
        self.assertIn('"6": "pending"', states)
        self.messages[2].delete.assert_not_awaited()
        self.record.edit.assert_awaited_once()

    async def test_unauthorized_owner_check(self):
        self.i.user.id = 444
        await self.service.run(self.i, 2)
        self.logs.send.assert_not_awaited()
        self.assertIn('não tem autorização', str(self.i.edit_original_response.call_args.kwargs['view'].to_components()))

    async def test_missing_permissions_prevents_delete(self):
        self.perms.manage_messages = False
        await self.service.execute(self.i, 3, None)
        self.logs.send.assert_not_awaited()

    async def test_missing_message_not_counted_deleted(self):
        self.messages[0].delete.side_effect = discord.NotFound(NS(status=404,reason='Missing'), 'Missing')
        await self.service.execute(self.i, 1, None)
        self.assertIn('Apagadas:** 0', str(self.i.edit_original_response.call_args.kwargs['view'].to_components()))

    async def test_archive_failure_keeps_local_final_and_reports(self):
        self.record.edit.side_effect = discord.Forbidden(NS(status=403, reason='Forbidden'), 'No access')
        with self.assertLogs('ryzebot.cleanup', level='ERROR'):
            await self.service.execute(self.i, 1, None)
        self.assertIn('deleted', (self.service.folder / 'limpeza-999.html').read_text())
        self.assertIn('Não consegui atualizar', str(self.i.edit_original_response.call_args.kwargs['view'].to_components()))

    async def test_command_registration(self):
        import bot
        command = bot.bot.tree.get_command('limpar', guild=discord.Object(id=cleanup.c.GUILD_ID))
        self.assertEqual(command.default_permissions.value, 0)
        self.assertEqual([p.name for p in command.parameters], ['quantidade','membro'])
        self.assertFalse(command.parameters[1].required)

    async def test_real_transcript_escapes_content_and_marks_outcome(self):
        self.mock_render.stop()
        author = NS(id=1, display_name='<script>user</script>', bot=False, display_avatar=None)
        message = NS(id=8, author=author, created_at=discord.utils.utcnow(), edited_at=None,
                     content='<script>alert(1)</script>', reference=None, attachments=[], components=[],
                     embeds=[], stickers=[], reactions=[])
        html = cleanup.render(self.channel, self.i.user, [message], {'8':'deleted'})
        self.assertIn('Exclusão confirmada', html)
        self.assertNotIn('<script>', html)
        self.assertIn('Content-Security-Policy', html)


if __name__ == '__main__':
    unittest.main()
