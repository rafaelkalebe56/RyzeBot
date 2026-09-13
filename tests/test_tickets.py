import asyncio
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
import discord
import config as c
from ticket_data import Store,CATEGORIES
from ticket_views import Panel,TicketView,RatingView,TicketForm,RatingForm,TranscriptButton,LogView,REDUCED_STAFF_NOTICE,reduced_staff,REDUCED_MODAL,Action,progress,reply
from tickets import Tickets
from transcripts import message_html,export_html,markdown,component_html,media_url


class StoreTests(unittest.TestCase):
    def test_limit_claim_rating_and_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp); s=Store(p)
            t=s.create(c.GUILD_ID,123,'Rafa','duvidas',['Ajuda'])
            with self.assertRaises(sqlite3.IntegrityError): s.create(c.GUILD_ID,123,'Rafa','bug',['erro'])
            s.update(t['id'],state='open',channel_id=100)
            self.assertTrue(s.claim(t['id'],234))
            self.assertFalse(s.claim(t['id'],345))
            s.update(t['id'],state='closed')
            self.assertFalse(s.rate(t['id'],999,5,'ótimo'))
            self.assertTrue(s.rate(t['id'],123,5,'ótimo'))
            self.assertFalse(s.rate(t['id'],123,1,'outra nota'))
            s.create(c.GUILD_ID,123,'Rafa','duvidas',['outra pergunta'])
            s.db.close(); s=Store(p)
            self.assertEqual(s.get(t['id'])['rating'],5)
            self.assertEqual(s.get(t['id'])['assignee_id'],234)
            s.db.close()


class TicketTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.guild=Mock(spec=discord.Guild,id=c.GUILD_ID,filesize_limit=10_000_000)
        self.role=Mock(spec=discord.Role,id=c.STAFF_ROLE_IDS[0]);self.role.is_default.return_value=False
        self.guild.get_role.return_value=self.role
        self.guild.default_role=Mock(spec=discord.Role,id=c.GUILD_ID)
        self.guild.me=Mock(spec=discord.Member,id=987)
        self.staff=Mock(spec=discord.Member,id=234,bot=False,roles=[self.role],guild=self.guild)
        self.owner=Mock(spec=discord.Member,id=123,bot=False,roles=[],guild=self.guild,display_name='Rafa',mention='<@123>')
        self.guild.get_member.return_value=self.owner
        self.bot=Mock(get_guild=Mock(return_value=self.guild),user=Mock(id=987),intents=Mock(message_content=True))
        self.s=Tickets(self.bot,Path(self.temp.name))

    async def asyncTearDown(self):
        await self.s.stop()
        self.temp.cleanup()

    def ticket(self):
        t=self.s.store.create(c.GUILD_ID,123,'Rafa','denuncia',['a']*5)
        self.s.store.update(t['id'],state='open',channel_id=100,message_id=200)
        return self.s.store.get(t['id'])

    def panel_channel(self, messages):
        channel=Mock(send=AsyncMock(),fetch_message=AsyncMock())
        channel.permissions_for.return_value=discord.Permissions(view_channel=True,read_message_history=True)
        async def history(**kwargs):
            self.assertIsNone(kwargs['limit'])
            for message in messages: yield message
        channel.history=Mock(side_effect=history)
        self.s.channel=AsyncMock(return_value=channel)
        return channel

    def panel_message(self, id=500):
        return Mock(id=id,author=Mock(id=987),components=[Mock(to_dict=Mock(return_value={
            'components':[{'components':[{'custom_id':'ryze:tickets:category:v1'}]}]}))],edit=AsyncMock())

    async def test_existing_panel_is_not_edited_or_duplicated(self):
        message=self.panel_message();channel=self.panel_channel([message])
        await self.s.ensure_panel()
        self.assertEqual(self.s.store.setting('panel_message'),'500')
        channel.fetch_message.return_value=message
        await self.s.ensure_panel()
        channel.send.assert_not_awaited();message.edit.assert_not_awaited()
        self.assertEqual(channel.history.call_count,1)

    async def test_concurrent_missing_panel_checks_send_once(self):
        messages=[];channel=self.panel_channel(messages)
        async def send(**kwargs):
            await asyncio.sleep(0)
            message=self.panel_message();messages.append(message)
            channel.fetch_message.return_value=message
            return message
        channel.send.side_effect=send
        await asyncio.gather(self.s.ensure_panel(),self.s.on_panel_delete(c.GUILD_ID,c.TICKET_PANEL_ID))
        channel.send.assert_awaited_once()

    async def test_deleted_panel_recreated_and_read_failure_does_not_duplicate(self):
        channel=self.panel_channel([])
        self.s.store.setting('panel_message',400)
        channel.fetch_message.side_effect=discord.NotFound(Mock(status=404,reason='gone'),'gone')
        channel.send.return_value=self.panel_message()
        await self.s.on_panel_delete(c.GUILD_ID,c.TICKET_PANEL_ID)
        channel.send.assert_awaited_once()
        self.assertEqual(self.s.store.setting('panel_message'),'500')
        channel.send.reset_mock()
        channel.fetch_message.side_effect=discord.Forbidden(Mock(status=403,reason='no access'),'no access')
        with self.assertRaises(discord.Forbidden): await self.s.ensure_panel()
        channel.send.assert_not_awaited()
        await self.s.on_panel_delete(c.GUILD_ID,123)
        channel.send.assert_not_awaited()

    async def test_views_and_forms_valid(self):
        for view in (Panel(self.s),TicketView(self.s),RatingView(self.s)):
            self.assertTrue(view.is_persistent())
            self.assertLessEqual(view.total_children_count,40)
            view.to_components()
        for key, (_,_,_,qs) in CATEGORIES.items():
            form=TicketForm(self.s,key)
            self.assertEqual(len(form.children),len(qs))
            data=form.to_dict()
            self.assertLessEqual(len(data['components']),5)
            self.assertEqual([x['label'] for x in data['components']],qs)
            t=self.s.store.create(c.GUILD_ID,1000+list(CATEGORIES).index(key),'Rafa',key,['@everyone *<script>*'*35]*len(qs))
            t.update(state='open',channel_id=100)
            v=TicketView(self.s,t)
            def text_size(items):
                return sum(len(x.get('content',''))+text_size(x.get('components',[])) for x in items)
            self.assertLess(text_size(v.to_components()),4000)
        self.assertTrue(RatingForm(self.s,1,5).comment.required)

    async def test_logs_use_components_and_schedule_notice(self):
        t=self.ticket();t.update(state='closed',closed_by=234,reason='Resolvido',rating=5,comment='Ótimo '*200)
        for kind in ('closed','rating','dm_failed'):
            view=LogView(t,kind,filename='ticket-0001.html')
            data=view.to_components()
            self.assertEqual(data[0]['type'],17)
            self.assertEqual(data[0]['accent_color'],c.CYAN)
            self.assertLess(view.total_children_count,40)
            if kind=='closed':
                files=[x for x in data[0]['components'] if x['type']==13]
                self.assertEqual(files[0]['file']['url'],'attachment://ticket-0001.html')
        self.assertIn(REDUCED_STAFF_NOTICE,json.dumps(Panel(self.s).to_components(),ensure_ascii=False))

    async def test_archived_permission_isolation(self):
        permissions=self.s.overwrites(self.guild,self.owner,archived=True)
        self.assertFalse(permissions[self.owner].view_channel)
        self.assertFalse(permissions[self.owner].send_messages)
        self.assertFalse(permissions[self.guild.default_role].view_channel)
        self.assertTrue(permissions[self.role].view_channel)
        self.assertFalse(permissions[self.role].send_messages)
        self.assertTrue(permissions[self.guild.me].send_messages)

    async def test_claim_race_and_author_cannot_claim(self):
        t=self.ticket(); self.s.refresh=AsyncMock()
        channel=Mock(send=AsyncMock());self.s.channel=AsyncMock(return_value=channel)
        other=Mock(spec=discord.Member,id=345,bot=False,roles=[self.role],guild=self.guild)
        result=await asyncio.gather(self.s.claim(t['id'],self.staff),self.s.claim(t['id'],other))
        self.assertEqual(sum(result),1)
        channel.send.assert_awaited_once()
        self.assertEqual(channel.send.call_args.kwargs['embed'].description,'<@234> assumiu o ticket.')
        self.s.store.update(t['id'],state='open',assignee_id=None)
        self.owner.roles=[self.role]
        self.assertFalse(await self.s.claim(t['id'],self.owner))

    async def test_unclaimed_ticket_and_owner_click_are_not_reported_as_claimed(self):
        t=self.ticket()
        rendered=json.dumps(TicketView(self.s,t).to_components(),ensure_ascii=False)
        self.assertIn('Aguardando atendimento',rendered)
        self.assertIsNone(t['assignee_id'])
        self.owner.roles=[self.role]
        i=Mock(user=self.owner,channel_id=100,guild_id=c.GUILD_ID)
        i.response.is_done.return_value=False;i.response.send_message=AsyncMock()
        await Action(self.s,'claim').callback(i)
        self.assertIn('Você é o autor',i.response.send_message.call_args.args[0])
        self.assertEqual(self.s.store.get(t['id'])['state'],'open')
        t.update(state='closed',closed_by=234,reason='Encerrado')
        for kind in ('closed','rating'):
            t.update(rating=5,comment='teste')
            rendered=json.dumps(LogView(t,kind).to_components(),ensure_ascii=False)
            self.assertIn('**Atendente:** Não assumido',rendered)

    async def test_reduced_staff_boundaries_and_modal_warning(self):
        from datetime import timedelta
        local=timezone(timedelta(hours=-3))
        for hour,minute,expected in [(7,59,True),(8,0,False),(11,59,False),(12,0,True),(12,59,True),(13,0,False),(22,59,False),(23,0,True),(0,0,True)]:
            self.assertEqual(reduced_staff(datetime(2026,9,12,hour,minute,tzinfo=local)),expected)
        for reduced in (True,False):
            with patch('ticket_views.reduced_staff',return_value=reduced):
                form=TicketForm(self.s,'denuncia').to_dict()
                self.assertEqual(len(form['components']),5)
                self.assertEqual(form['components'][0].get('description'),REDUCED_MODAL if reduced else None)

    async def test_loading_is_replaced_by_result_or_wait(self):
        from ticket_data import WAITING,CLOCK
        i=Mock(extras={},edit_original_response=AsyncMock())
        i.response.defer=AsyncMock();i.followup.send=AsyncMock()
        await progress(i,'Criando seu ticket…')
        first=json.dumps(i.edit_original_response.call_args.kwargs['view'].to_components(),ensure_ascii=False)
        self.assertIn(WAITING,first)
        await reply(i,self.s.creation_wait_message())
        last=json.dumps(i.edit_original_response.call_args.kwargs['view'].to_components(),ensure_ascii=False)
        self.assertNotIn(WAITING,last);self.assertIn(CLOCK,last)
        self.assertNotIn('ticket_progress',i.extras)
        i.followup.send.assert_not_awaited()

    async def test_old_panel_clock_is_upgraded_only_once(self):
        from ticket_data import CLOCK
        message=self.panel_message()
        message.components=[Mock(to_dict=Mock(return_value={'type':10,'content':'🕒 Aviso'}))]
        await self.s.upgrade_panel_clock(message)
        message.edit.assert_awaited_once()
        rendered=json.dumps(message.edit.call_args.kwargs['view'].to_components(),ensure_ascii=False)
        self.assertIn(CLOCK,rendered)
        message.components=[Mock(to_dict=Mock(return_value={'type':10,'content':CLOCK+' Aviso'}))]
        await self.s.upgrade_panel_clock(message)
        message.edit.assert_awaited_once()

    async def test_auto_claim_only_staff_messages(self):
        t=self.ticket();self.s.claim=AsyncMock()
        for author in [self.owner,Mock(spec=discord.Member,id=456,bot=True,guild=self.guild,roles=[self.role])]:
            await self.s.on_message(Mock(author=author,guild=self.guild,channel=Mock(id=100)))
        self.s.claim.assert_not_awaited()
        await self.s.on_message(Mock(author=self.staff,guild=self.guild,channel=Mock(id=100)))
        self.s.claim.assert_awaited_once_with(t['id'],self.staff)

    async def test_two_forms_create_one_ticket(self):
        i=Mock(user=self.owner,guild=self.guild,guild_id=c.GUILD_ID)
        i.response.is_done.return_value=True;i.followup.send=AsyncMock()
        self.s.preflight=AsyncMock()
        async def finish(t,guild,owner):
            await asyncio.sleep(0)
            self.s.store.update(t['id'],state='open',channel_id=100)
        self.s.finish_create=AsyncMock(side_effect=finish)
        await asyncio.gather(self.s.create(i,'duvidas',['ajuda']),self.s.create(i,'duvidas',['ajuda']))
        self.assertEqual(self.s.finish_create.await_count,1)

    async def test_close_exports_before_archiving_and_resumes(self):
        t=self.ticket()
        channel=Mock(id=100,category_id=c.TICKET_OPEN_CATEGORY_ID,mention='<#100>',edit=AsyncMock())
        archive=Mock(spec=discord.CategoryChannel,id=c.TICKET_ARCHIVE_CATEGORY_ID,channels=[])
        logs=Mock(send=AsyncMock(return_value=Mock(id=999)))
        logs.permissions_for.return_value.view_channel=False
        self.s.channel=AsyncMock(side_effect=lambda guild,id: {100:channel,c.TICKET_ARCHIVE_CATEGORY_ID:archive,c.TICKET_LOG_ID:logs}[id])
        self.s.refresh=AsyncMock();self.s.deliver_dm=AsyncMock()
        with patch('tickets.export_html',new=AsyncMock(side_effect=OSError('disk failure'))):
            with self.assertRaises(OSError): await self.s.close_ticket(t['id'],self.staff,'Resolvido')
        self.assertEqual(self.s.store.get(t['id'])['state'],'closing')
        self.assertFalse(any('category' in call.kwargs for call in channel.edit.call_args_list))
        logs.send.assert_not_awaited();self.s.deliver_dm.assert_not_awaited()
        async def export(ch,t,path): path.write_text('html',encoding='utf-8')
        with patch('tickets.export_html',new=AsyncMock(side_effect=export)):
            await self.s.close_ticket(t['id'],self.staff,'Novo motivo')
        final=self.s.store.get(t['id'])
        self.assertEqual(final['state'],'closed')
        self.assertEqual(final['reason'],'Resolvido')
        perms=channel.edit.call_args.kwargs['overwrites']
        self.assertFalse(perms[self.owner].view_channel)
        logs.send.assert_awaited_once();self.s.deliver_dm.assert_awaited_once()

    async def test_nonstaff_cannot_close(self):
        t=self.ticket()
        with self.assertRaises(ValueError): await self.s.close_ticket(t['id'],self.owner,'teste')
        self.assertEqual(self.s.store.get(t['id'])['state'],'open')

    async def test_recovery_refreshes_claim_and_releases_deleted_channel(self):
        t=self.ticket()
        error=discord.NotFound(Mock(status=404,reason='Not Found'), 'gone')
        self.s.channel=AsyncMock(side_effect=error)
        self.guild.fetch_channel=AsyncMock(side_effect=error)
        await self.s.recover()
        self.assertIsNone(self.s.store.active(c.GUILD_ID,123))
        self.s.store.update(t['id'],state='claimed',assignee_id=234)
        self.s.channel=AsyncMock(return_value=Mock())
        self.s.pending_refresh.add(t['id'])
        self.s.refresh=AsyncMock();self.s.schedule_name=Mock()
        await self.s.recover()
        self.s.refresh.assert_awaited_once()

    async def test_blocked_dm_is_recorded_without_reopening_ticket(self):
        t=self.ticket();self.s.store.update(t['id'],state='closed')
        user=Mock(create_dm=AsyncMock(side_effect=discord.Forbidden(Mock(status=403,reason='Forbidden'),'closed')))
        self.bot.get_user.return_value=user
        logs=Mock(send=AsyncMock());self.s.channel=AsyncMock(return_value=logs)
        await self.s.deliver_dm(self.s.store.get(t['id']))
        closed=self.s.store.get(t['id'])
        self.assertEqual(closed['state'],'closed')
        self.assertEqual(closed['dm_failed'],1)
        logs.send.assert_awaited_once()

    async def test_rating_and_transcript_owner_check(self):
        t=self.ticket();self.s.store.update(t['id'],state='closed',dm_message_id=300)
        view=RatingView(self.s)
        i=Mock(message=Mock(id=300),user=Mock(id=666),guild_id=None)
        i.response.is_done.return_value=False;i.response.send_message=AsyncMock();i.response.send_modal=AsyncMock()
        for button in view.children[0].children[0].children:
            await button.callback(i)
        await TranscriptButton(self.s).callback(i)
        self.assertEqual(i.response.send_message.await_count,6)
        i.response.send_modal.assert_not_awaited()
        i.user.id=123
        await view.children[0].children[0].children[4].callback(i)
        i.response.send_modal.assert_awaited_once()


class HtmlTests(unittest.IsolatedAsyncioTestCase):
    async def test_discord_formatting_and_safe_components(self):
        guild=Mock();guild.get_member.return_value=Mock(display_name='Rafa')
        rendered=markdown('**Olá** <@123> <:estrela:1548413001990799411>\n> texto\n\n`<@123>`\n\n||segredo||\n\n__sublinhado__',guild)
        self.assertIn('<strong>Olá</strong>',rendered)
        self.assertIn('class="mention">@Rafa',rendered)
        self.assertIn('cdn.discordapp.com/emojis/1548413001990799411.png',rendered)
        self.assertIn('<code>&lt;@123&gt;</code>',rendered)
        self.assertIn('class="spoiler"',rendered)
        self.assertIn('<u>sublinhado</u>',rendered)
        self.assertIn('<blockquote>',rendered)
        unsafe=markdown('<script>alert(1)</script> [x](javascript:alert(1))')
        self.assertNotIn('<script>',unsafe);self.assertNotIn('href="javascript:',unsafe)
        self.assertEqual(media_url('https://cdn.discordapp.com.evil.example/x.png'),'')
        data={'type':17,'accent_color':c.CYAN,'components':[{'type':10,'content':'**teste**'}, {'type':1,'components':[{'type':2,'label':'Encerrar','style':4}]}]}
        rendered=component_html(data)
        self.assertIn('class="container"',rendered);self.assertIn('style-4',rendered)

    async def test_html_escapes_and_reads_all_messages(self):
        m=Mock(content='<script>alert(1)</script>',components=[],embeds=[],edited_at=None,
               created_at=datetime.now(timezone.utc),author=Mock(display_name='<img onerror=x>',id=123))
        m.attachments=[Mock(url='javascript:alert(1)',filename='bad'),Mock(url='https://example.com/file.png',filename='<proof>')]
        rendered=message_html(m)
        self.assertNotIn('<script>',rendered);self.assertNotIn('javascript:',rendered)
        self.assertIn('&lt;script&gt;',rendered);self.assertIn('&lt;proof&gt;',rendered)
        async def history(**kwargs):
            self.assertIsNone(kwargs['limit']);self.assertTrue(kwargs['oldest_first'])
            for _ in range(3): yield m
        channel=Mock(history=history)
        ticket=dict(id=1,category='duvidas',answers=json.dumps(['hello']),owner_id=123,owner_name='Rafa',assignee_id=234,closed_by=234,closed_at='now',reason='done')
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'test.html';await export_html(channel,ticket,path)
            self.assertEqual(path.read_text(encoding='utf-8').count('<article '),3)
            self.assertFalse(path.with_suffix('.tmp').exists())


if __name__=='__main__': unittest.main()
