const {parseVCF,parseCSV}=require('./extract-parsers.js');
const vcf=`BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Erika Mustermann\r\nN:Mustermann;Erika;;;\r\nORG:Beispiel GmbH;\r\nitem1.ADR;TYPE=HOME:;;Heidestraße 17;Köln;;51147;Deutschland\r\nitem1.X-ABADR:de\r\nADR;TYPE=WORK:;c/o Lager;Am Hafen 3\\nTor 2;Hamburg;;20457;\r\nEND:VCARD\r\nBEGIN:VCARD\r\nVERSION:2.1\r\nN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:M=C3=BCller;J=C3=BCrgen\r\nADR;HOME;ENCODING=QUOTED-PRINTABLE:;;Stra=C3=9Fe 1;M=C3=BCn=\r\nchen;;80331;\r\nEND:VCARD\r\nBEGIN:VCARD\r\nFN:Ohne Adresse\r\nEND:VCARD\r\n`;
console.log(parseVCF(vcf));
const csvNew=`First Name,Middle Name,Last Name,Organization Name,Address 1 - Label,Address 1 - Formatted,Address 1 - Street,Address 1 - City,Address 1 - PO Box,Address 1 - Region,Address 1 - Postal Code,Address 1 - Country,Address 1 - Extended Address\nMax,,Beispiel,,Home,"Lindenweg 4\n66111 Saarbrücken",Lindenweg 4,Saarbrücken,,,66111,Germany,\nNur,,Formatted,,,"Ringstr. 9\n10115 Berlin\nDeutschland",,,,,,,\n`;
console.log(parseCSV(csvNew));
const csvOld=`Name,Given Name,Family Name,Organization 1 - Name,Address 1 - Type,Address 1 - Formatted,Address 1 - Street,Address 1 - City,Address 1 - Postal Code,Address 1 - Country\nAnna Alt,Anna,Alt,Firma X,* Work,,"Bahnhofstr. 2",Wien,1010,Österreich\n`;
console.log(parseCSV(csvOld));
