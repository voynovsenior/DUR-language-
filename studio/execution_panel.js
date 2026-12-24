'use strict';
// One explicit profile per command. The displayed transcript belongs to the
// captured editor buffer even if the user edits or changes tabs meanwhile.
(function(root){
  const LABELS=new Map([['legacy','DUR · обычный'],['typed','Genesis · IR8 Bool']]);
  function createExecutionPanel({api,profile,check,run,task,state,log,report,getActive}){
    let busy=false;
    function controls(){
      check.disabled=run.disabled=profile.disabled=busy;
      profile.setAttribute('data-profile',profile.value);
    }
    controls();
    profile.onchange=()=>{
      controls();
      const label=LABELS.get(profile.value);
      if(label&&!busy)state('Режим: '+label);
    };
    async function command(mode){
      const doc=getActive();
      if(busy||!doc||!['check','run'].includes(mode))return;
      const selected=profile.value,label=LABELS.get(selected);
      if(!label){report(new Error('Неизвестный режим выполнения.'));task.textContent='ОШИБКА';return;}
      // Capture immutable values before IPC. No source-dependent selection,
      // no automatic switching after refusal, and no retry on missing binary.
      const snapshot=doc.text,name=doc.name;
      busy=true;controls();task.textContent=mode==='run'?'RUN':'CHECK';
      state('Компилятор работает · '+label+'…');
      log('meta',(mode==='run'?'▶ Запуск · ':'✓ Проверка · ')+label+' · '+name+
        (snapshot!==doc.saved?' (несохранённый буфер)':''));
      const stale=()=>getActive()!==doc||doc.text!==snapshot||doc.name!==name;
      try{
        const result=await api.execute(mode,snapshot,selected);
        if(!result||result.profile!==selected||typeof result.ok!=='boolean'||
          typeof result.stdout!=='string'||typeof result.stderr!=='string'||
          !Number.isFinite(result.elapsed)||result.elapsed<0)
          throw new Error('Ответ компилятора не соответствует выбранному режиму.');
        if(selected==='typed'){
          const expected=mode==='check'?'checked':'returned';
          const outcome=result.outcome;
          if((result.ok&&outcome!==expected)||(!result.ok&&!(outcome==='error'||(mode==='run'&&outcome==='trapped')))||(!result.ok&&result.stdout!==''))
            throw new Error('Некорректный результат Genesis IR8.');
          if(mode==='run'&&result.ok&&(!result.value||typeof result.value.int!=='string'||
            !/^(0|-?[1-9][0-9]{0,18})$/.test(result.value.int)||BigInt(result.value.int)<-(2n**63n)||
            BigInt(result.value.int)>2n**63n-1n||result.stdout.trim()!==result.value.int))
            throw new Error('Некорректное возвращённое значение Genesis IR8.');
        }
        if(result.stdout.trimEnd())log('out',result.stdout.trimEnd());
        if(result.stderr.trimEnd())log('error',result.stderr.trimEnd());
        const status=result.ok?'Успешно':result.outcome==='trapped'?'Ловушка выполнения':'Ошибка';
        log(result.ok?'ok':'error',status+' · '+label+' · '+result.elapsed+' мс'+(stale()?' · предыдущий снимок буфера':''));
        task.textContent=result.ok?'ГОТОВО':'ОШИБКА';
        state(status+': '+name+' · '+label+(stale()?' (предыдущий снимок)':''));
      }catch(e){report(e);task.textContent='ОШИБКА';if(stale())log('meta','Результат относился к предыдущему снимку буфера.');}
      finally{busy=false;controls();}
    }
    return {command};
  }
  if(typeof module==='object'&&module.exports)module.exports={createExecutionPanel};
  else root.createExecutionPanel=createExecutionPanel;
})(typeof window==='object'?window:globalThis);
