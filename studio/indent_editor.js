'use strict';
// Transform only touched lines; use textarea UTF-16 offsets exactly as the DOM.
(function(root){
  const LIMIT=65536,SPACES='    ';
  function boundary(s,i){
    if(i===0||i===s.length)return true;
    const a=s.charCodeAt(i-1),b=s.charCodeAt(i);
    return !(a>=0xd800&&a<=0xdbff&&b>=0xdc00&&b<=0xdfff);
  }
  function indentEdit(text,start,end,unindent=false){
    if(typeof text!=='string'||text.length>LIMIT||!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||
       start<0||end<start||end>text.length||!boundary(text,start)||!boundary(text,end))return null;
    if(start===end&&!unindent){
      if(text.length+4>LIMIT)return null;
      return {from:start,to:end,replacement:SPACES,start:start+4,end:start+4};
    }
    const first=text.lastIndexOf('\n',start-1)+1; // special-case offset zero below
    const from=start===0?0:first;
    const effectiveEnd=end>start&&text[end-1]==='\n'?end-1:end;
    const newline=text.indexOf('\n',effectiveEnd),to=newline===-1?text.length:newline;
    const lines=text.slice(from,to).split('\n'),edits=[];
    let at=from;
    const replacement=lines.map(line=>{
      let removed=0;
      if(unindent){removed=line.startsWith('\t')?1:Math.min(4,/^ */.exec(line)[0].length);}
      const added=unindent?'':SPACES;
      if(removed||added)edits.push({at,removed,added:added.length});
      at+=line.length+1;
      return added+line.slice(removed);
    }).join('\n');
    if(!edits.length||text.length-(to-from)+replacement.length>LIMIT)return null;
    function map(offset,stickLeft=false){
      let delta=0;
      for(const e of edits){
        if(offset<e.at)break;
        if(offset===e.at&&stickLeft)return offset+delta;
        if(offset<e.at+e.removed)return e.at+delta;
        delta+=e.added-e.removed;
      }
      return offset+delta;
    }
    return {from,to,replacement,start:map(start,start!==end&&start===from),end:map(end)};
  }
  function bindIndent({source,doc}){
    source.addEventListener('keydown',e=>{
      if(e.key!=='Tab'||e.ctrlKey||e.altKey||e.metaKey||e.isComposing)return;
      e.preventDefault();
      const direction=source.selectionDirection,edit=indentEdit(source.value,source.selectionStart,source.selectionEnd,e.shiftKey);
      if(!edit)return;
      const before=source.value,original=[source.selectionStart,source.selectionEnd];
      source.setSelectionRange(edit.from,edit.to);
      // One native undo transaction. The renderer's existing input handler
      // updates the draft, diagnostics and syntax overlay after the edit.
      const expected=before.slice(0,edit.from)+edit.replacement+before.slice(edit.to);
      doc.execCommand(edit.replacement?'insertText':'delete',false,edit.replacement||undefined);
      if(source.value===expected)source.setSelectionRange(edit.start,edit.end,direction);
      else if(source.value===before)source.setSelectionRange(...original,direction);
    });
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={indentEdit,bindIndent};
  else root.bindEditorIndent=bindIndent;
})(globalThis);
