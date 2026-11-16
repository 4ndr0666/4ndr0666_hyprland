"""Lossless, bounded JSONC edits for the approved Waybar idle migration."""
import json
import re

TOKEN=re.compile(r'\s+|//[^\n]*|/\*.*?\*/|"(?:[^"\\]|\\.)*"|[{}\[\]:,]|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|true|false|null',re.S)


class Jsonc:
    def __init__(self,text,allow_duplicate_unrelated=False,allow_terminal_root_comma=False):
        if len(text.encode())>262144:raise ValueError('JSONC exceeds256KiB')
        self.text=text;self.tokens=[];self.nodes=[];self.duplicates=[];self.allow_duplicate_unrelated=allow_duplicate_unrelated;pos=1 if text.startswith('\ufeff') else 0
        while pos<len(text):
            match=TOKEN.match(text,pos)
            if not match:raise ValueError('Invalid JSONC token at '+str(pos))
            token=match.group();pos=match.end()
            if token.isspace() or token.startswith(('//','/*')):continue
            self.tokens.append((token,match.start(),match.end()))
        self.index=0;self.root=self.value((),0);self.compatibility=[]
        if allow_terminal_root_comma and isinstance(self.root['value'],(dict,list)) and [t[0] for t in self.tokens[self.index:]]==[',']:
            self.index+=1;self.compatibility.append('unchanged-terminal-root-comma')
        if self.index!=len(self.tokens):raise ValueError('Trailing JSONC data')
    def peek(self):return self.tokens[self.index][0] if self.index<len(self.tokens) else None
    def take(self,expected=None):
        if self.index>=len(self.tokens):raise ValueError('Unexpected JSONC end')
        token=self.tokens[self.index];self.index+=1
        if expected is not None and token[0]!=expected:raise ValueError('Expected JSONC '+expected)
        return token
    def value(self,path,depth):
        if depth>64:raise ValueError('JSONC nesting exceeds64')
        token,start,end=self.take();node=dict(path=path,start=start,end=end);self.nodes.append(node)
        if token in ['{','[']:
            is_object=token=='{';value={} if is_object else [];close='}' if is_object else ']';last=None
            while self.peek()!=close:
                if is_object:
                    key_token,key_start,_=self.take()
                    if not key_token.startswith('"'):raise ValueError('JSONC object key must be a string')
                    key=json.loads(key_token)
                    if key in value:
                        critical=key in ['include','modules','modules-left','modules-center','modules-right'] or any(isinstance(p,str) and p.split('#',1)[0] in ['idle_inhibitor','custom/hypridle'] for p in path+(key,))
                        if critical or not self.allow_duplicate_unrelated:raise ValueError('Duplicate JSONC key: '+key)
                        self.duplicates.append(path+(key,))
                    self.take(':');child=self.value(path+(key,),depth+1);value[key]=child['value'];child['member_start']=key_start
                else:
                    child=self.value(path+(len(value),),depth+1);value.append(child['value'])
                child['member_end']=child['end'];last=child
                if self.peek()!=',':break
                child['member_end']=self.take(',')[2]
            _,close_start,end=self.take(close);node.update(close=close_start,last_comma=last is not None and last['member_end']!=last['end'])
        else:value=json.loads(token)
        node.update(value=value,end=end);return node


def migrate_waybar(raw,legacy):
    text=raw.decode('utf-8');parsed=Jsonc(text,allow_duplicate_unrelated=True,allow_terminal_root_comma=True);edits=[];changes=[]
    for node in parsed.nodes:
        path=node['path'];value=node['value']
        top=bool(path) and (len(path)==1 or len(path)==2 and isinstance(path[0],int))
        if top and path[-1]=='custom/hypridle':
            if value!=legacy:raise ValueError('Personal custom idle definition differs; preserved for review')
            edits.append((node['member_start'],node['member_end'],''));changes.append('retire-custom-definition')
        elif top and isinstance(path[-1],str) and path[-1].split('#',1)[0]=='idle_inhibitor':
            if not isinstance(value,dict):raise ValueError('Native idle definition must be an object')
            if any(key in value for key in ['on-click','exec','return-type','exec-on-event']):raise ValueError('Personal native idle action requires review; preserved')
            if value.get('on-click-right','hyprlock') not in ['hyprlock','$HOME/.config/hypr/scripts/LockScreen.sh']:raise ValueError('Personal right-click action preserved for review')
            if 'on-click-right' not in value:
                comma='' if not value or node['last_comma'] else ','
                edits.append((node['close'],node['close'],comma+'\n    "on-click-right": "hyprlock"\n'));changes.append('native-right-click-lock')
        elif isinstance(value,str) and value.startswith('custom/hypridle'):
            if len(path)>1 and path[-2] in ['modules','modules-left','modules-center','modules-right']:
                if value!='custom/hypridle':raise ValueError('Named custom idle instance requires review; preserved')
                parent=parsed.root['value']
                for component in path[:-1]:parent=parent[component]
                if 'idle_inhibitor' in parent or parent.index(value)!=path[-1]:
                    edits.append((node['start'],node['member_end'],''));changes.append('deduplicate-native-reference')
                else:
                    edits.append((node['start'],node['end'],'"idle_inhibitor"'));changes.append('native-module-reference')
    for start,end,new in sorted(edits,reverse=True):text=text[:start]+new+text[end:]
    Jsonc(text,allow_duplicate_unrelated=True,allow_terminal_root_comma=True)
    return text.encode(),changes
